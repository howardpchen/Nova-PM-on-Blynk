# Nova PM on Blynk

Read particulate matter data from an SDS011 sensor and publish PM2.5 / PM10 values to Blynk virtual datastreams.

The current hardware is an SDS011 particulate sensor attached through a CH340 USB serial adapter. The default Linux device path is the stable `/dev/serial/by-id/usb-1a86_USB2.0-Serial-if00-port0` symlink.

## What It Does

- Reads SDS011 reporting frames over serial at 9600 baud.
- Verifies the SDS011 frame header, footer, and checksum.
- Prints readings as text, JSON, or CSV.
- Optionally pushes PM2.5 and PM10 values to Blynk.
- Provides a cron-friendly wrapper with locking and log output.

## Blynk Datastreams

The default pins are:

- `V0`: PM2.5, in `ug/m3`
- `V1`: PM10, in `ug/m3`

Set different pins with `BLYNK_PM25_PIN` and `BLYNK_PM10_PIN`.

## Setup

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` and set `BLYNK_TOKEN` to the Blynk device auth token. Do not commit `.env`.

Linux serial permissions usually require the user to be in the `dialout` group:

```bash
sudo usermod -aG dialout "$USER"
```

Start a new login session after changing group membership.

## Usage

Read one frame and print it:

```bash
python3 scripts/sds011_read.py --count 1
```

Print JSON:

```bash
python3 scripts/sds011_read.py --count 1 --format json
```

Push one reading to Blynk:

```bash
set -a
. ./.env
set +a
python3 scripts/sds011_read.py --count 1 --blynk-only --blynk-verbose
```

Run the cron wrapper once:

```bash
scripts/sds011_blynk_update.sh
```

By default, the wrapper writes to `logs/sds011-blynk.log` and uses `.env` in the project root. Override paths with `LOG_FILE`, `LOCK_FILE`, or `ENV_FILE`.

## Cron

Example once-per-minute crontab entry:

```cron
* * * * * /path/to/Nova-PM-on-Blynk/scripts/sds011_blynk_update.sh
```

The wrapper uses `flock` so overlapping runs are skipped instead of piling up.

## Development

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
ruff check .
pytest
bandit -q -r scripts
```

## Security Notes

- Keep the Blynk token in `.env` or a process environment variable.
- Prefer environment variables over `--blynk-token`; command-line arguments can be visible to other local users through process listings.
- Logs include readings and Blynk response status, not the token.
- `.env`, logs, caches, and build artifacts are ignored by git.
