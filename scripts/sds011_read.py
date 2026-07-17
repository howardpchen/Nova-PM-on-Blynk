#!/usr/bin/env python3
"""Read SDS011 particulate matter sensor frames and optionally publish to Blynk."""

from __future__ import annotations

import argparse
import csv
import http.client
import json
import os
import re
import sys
import time
from dataclasses import asdict, dataclass, fields
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode

import serial


DEFAULT_PORT = "/dev/serial/by-id/usb-1a86_USB2.0-Serial-if00-port0"
DEFAULT_BLYNK_SERVER = "blynk.cloud"
DEFAULT_BAUD = 9600
DEFAULT_TIMEOUT_SECONDS = 10.0
BLYNK_SERVER_PATTERN = re.compile(r"^[A-Za-z0-9.-]+(?::[0-9]+)?$")


@dataclass(frozen=True)
class Reading:
    timestamp: str
    pm25_ug_m3: float
    pm10_ug_m3: float
    sensor_id: str


def read_frame(ser: serial.Serial) -> bytes:
    """Return the next valid-length SDS011 reporting frame."""
    while True:
        head = ser.read(1)
        if not head:
            raise TimeoutError("timed out waiting for SDS011 frame header")
        if head[0] != 0xAA:
            continue

        rest = ser.read(9)
        if len(rest) != 9:
            raise TimeoutError("timed out while reading SDS011 frame body")

        frame = head + rest
        if frame[1] == 0xC0 and frame[9] == 0xAB:
            return frame


def parse_frame(frame: bytes) -> Reading:
    if len(frame) != 10 or frame[0] != 0xAA or frame[1] != 0xC0 or frame[9] != 0xAB:
        raise ValueError(f"not an SDS011 reporting frame: {frame.hex(' ')}")

    checksum = sum(frame[2:8]) & 0xFF
    if checksum != frame[8]:
        raise ValueError(
            f"bad checksum for frame {frame.hex(' ')}: "
            f"expected {checksum:02x}, got {frame[8]:02x}"
        )

    pm25 = (frame[2] + frame[3] * 256) / 10.0
    pm10 = (frame[4] + frame[5] * 256) / 10.0
    sensor_id = f"{frame[7]:02x}{frame[6]:02x}"
    return Reading(
        timestamp=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        pm25_ug_m3=pm25,
        pm10_ug_m3=pm10,
        sensor_id=sensor_id,
    )


def emit_text(reading: Reading) -> None:
    print(
        f"{reading.timestamp} "
        f"PM2.5={reading.pm25_ug_m3:.1f} ug/m3 "
        f"PM10={reading.pm10_ug_m3:.1f} ug/m3 "
        f"id={reading.sensor_id}"
    )


def push_blynk(
    reading: Reading,
    *,
    server: str,
    token: str,
    pm25_pin: str,
    pm10_pin: str,
    timeout: float,
) -> str:
    if not BLYNK_SERVER_PATTERN.fullmatch(server):
        raise RuntimeError(f"invalid Blynk server name: {server!r}")

    query = urlencode(
        {
            "token": token,
            pm25_pin: f"{reading.pm25_ug_m3:.1f}",
            pm10_pin: f"{reading.pm10_ug_m3:.1f}",
        }
    )
    path = f"/external/api/batch/update?{query}"
    connection = http.client.HTTPSConnection(server, timeout=timeout)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        body = response.read().decode("utf-8", errors="replace")
        if response.status != 200:
            raise RuntimeError(f"Blynk update failed with HTTP {response.status}: {body}")
        return body
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Blynk update failed with HTTP {exc.code}: {body}") from exc
    except URLError as exc:
        raise RuntimeError(f"Blynk update failed: {exc.reason}") from exc
    except OSError as exc:
        raise RuntimeError(f"Blynk update failed: {exc}") from exc
    finally:
        connection.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--port",
        default=os.environ.get("SDS011_PORT", DEFAULT_PORT),
        help=f"serial port path, default: {DEFAULT_PORT}",
    )
    parser.add_argument("--baud", type=int, default=DEFAULT_BAUD, help=f"serial baud rate, default: {DEFAULT_BAUD}")
    parser.add_argument("--count", type=int, default=1, help="number of readings to print; 0 means forever")
    parser.add_argument("--interval", type=float, default=0.0, help="minimum seconds between readings")
    parser.add_argument("--format", choices=("text", "json", "csv"), default="text")
    parser.add_argument("--raw", action="store_true", help="include raw frame bytes in text output")
    parser.add_argument(
        "--blynk-token",
        default=os.environ.get("BLYNK_TOKEN") or os.environ.get("BLYNK_AQ_DEVICE"),
        help="Blynk token; defaults to BLYNK_TOKEN or BLYNK_AQ_DEVICE",
    )
    parser.add_argument("--blynk-server", default=os.environ.get("BLYNK_SERVER", DEFAULT_BLYNK_SERVER))
    parser.add_argument("--blynk-pm25-pin", default=os.environ.get("BLYNK_PM25_PIN", "V0"))
    parser.add_argument("--blynk-pm10-pin", default=os.environ.get("BLYNK_PM10_PIN", "V1"))
    parser.add_argument("--blynk-timeout", type=float, default=DEFAULT_TIMEOUT_SECONDS)
    parser.add_argument("--blynk-verbose", action="store_true", help="print Blynk response after each update")
    parser.add_argument(
        "--blynk-only",
        action="store_true",
        help="push readings to Blynk without printing each reading locally",
    )
    return parser


def emit_reading(
    reading: Reading,
    *,
    output_format: str,
    raw_frame: bytes | None = None,
    csv_writer: csv.DictWriter | None = None,
) -> None:
    if output_format == "json":
        print(json.dumps(asdict(reading), separators=(",", ":")))
    elif output_format == "csv":
        if csv_writer is None:
            raise RuntimeError("CSV output requested without a CSV writer")
        csv_writer.writerow(asdict(reading))
    else:
        emit_text(reading)
        if raw_frame is not None:
            print(f"raw={raw_frame.hex(' ')}")


def main() -> int:
    args = build_parser().parse_args()

    if args.blynk_only and not args.blynk_token:
        print("--blynk-only was set, but no Blynk token was provided", file=sys.stderr)
        print("set BLYNK_TOKEN or pass --blynk-token", file=sys.stderr)
        return 2
    if args.blynk_verbose and not args.blynk_token:
        print("warning: --blynk-verbose was set, but no Blynk token was provided", file=sys.stderr)
        print("no Blynk update will be attempted", file=sys.stderr)

    readings_seen = 0
    csv_writer = None

    try:
        with serial.Serial(args.port, args.baud, timeout=DEFAULT_TIMEOUT_SECONDS) as ser:
            if args.format == "csv" and not args.blynk_only:
                csv_writer = csv.DictWriter(sys.stdout, fieldnames=[field.name for field in fields(Reading)])
                csv_writer.writeheader()

            while args.count == 0 or readings_seen < args.count:
                frame = read_frame(ser)
                reading = parse_frame(frame)

                if not args.blynk_only:
                    emit_reading(
                        reading,
                        output_format=args.format,
                        raw_frame=frame if args.raw else None,
                        csv_writer=csv_writer,
                    )

                if args.blynk_token:
                    blynk_response = push_blynk(
                        reading,
                        server=args.blynk_server,
                        token=args.blynk_token,
                        pm25_pin=args.blynk_pm25_pin,
                        pm10_pin=args.blynk_pm10_pin,
                        timeout=args.blynk_timeout,
                    )
                    if args.blynk_verbose:
                        print(f"blynk={blynk_response or 'ok'}")

                sys.stdout.flush()
                readings_seen += 1
                if args.interval:
                    time.sleep(args.interval)

    except PermissionError as exc:
        print(f"permission denied opening {args.port}: {exc}", file=sys.stderr)
        print("add this user to dialout and start a new login session", file=sys.stderr)
        return 13
    except RuntimeError as exc:
        print(f"sds011_read: {exc}", file=sys.stderr)
        return 1
    except (serial.SerialException, TimeoutError, ValueError) as exc:
        print(f"sds011_read: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
