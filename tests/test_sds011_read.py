import importlib.util
import sys
from pathlib import Path

import pytest


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "sds011_read.py"
SPEC = importlib.util.spec_from_file_location("sds011_read", SCRIPT_PATH)
sds011_read = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules[SPEC.name] = sds011_read
SPEC.loader.exec_module(sds011_read)


def test_parse_valid_sds011_frame():
    frame = bytes.fromhex("aa c0 54 00 68 00 70 f7 23 ab")

    reading = sds011_read.parse_frame(frame)

    assert reading.pm25_ug_m3 == 8.4
    assert reading.pm10_ug_m3 == 10.4
    assert reading.sensor_id == "f770"


def test_parse_rejects_bad_checksum():
    frame = bytes.fromhex("aa c0 54 00 68 00 70 f7 22 ab")

    with pytest.raises(ValueError, match="bad checksum"):
        sds011_read.parse_frame(frame)


def test_parse_rejects_non_reporting_frame():
    frame = bytes.fromhex("aa c5 54 00 68 00 70 f7 23 ab")

    with pytest.raises(ValueError, match="not an SDS011 reporting frame"):
        sds011_read.parse_frame(frame)
