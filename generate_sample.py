#!/usr/bin/env python3
"""
generate_sample.py — generate and (optionally) send sample device events to the /ingest API.

- Uses only Python standard library.
- Accepts CLI args via argparse.
- Supports dry-run mode that writes the generated JSON to a file.

Examples:
  # Dry run: write combined payload to sample.json
  python generate_sample.py --start-date 2023-06-15 --end-date 2023-06-16 --per-day 5 --dry-run

  # Dry run to a custom file
  python generate_sample.py --dry-run --output my_sample.json

  # POST to API (make sure the URL includes the stage, e.g., /prod)
  python generate_sample.py --api https://abc123.execute-api.eu-west-1.amazonaws.com/prod \
    --start-date 2023-06-15 --end-date 2023-06-16 --per-day 25
"""

import argparse
import datetime as dt
import json
import random
import sys
import urllib.request
from typing import List, Dict


DEVICE_TYPES = ["laptop", "server", "phone", "tablet"]
STATES = ["erased", "erasure failed"]


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Generate and send sample device events to /ingest")
    p.add_argument(
        "--api",
        help="Base API URL including stage, e.g. https://<id>.execute-api.<region>.amazonaws.com/prod",
    )
    p.add_argument(
        "--start-date",
        dest="start_date",
        help="Start date (YYYY-MM-DD). Default: today (UTC)",
    )
    p.add_argument(
        "--end-date",
        dest="end_date",
        help="End date (YYYY-MM-DD, inclusive). Default: start-date",
    )
    p.add_argument(
        "--per-day",
        type=int,
        default=5,
        help="Number of events to generate per day (default: 5)",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Do not POST; write JSON payload to file instead",
    )
    p.add_argument(
        "--output",
        default="sample.json",
        help="Output file path when --dry-run is set (default: sample.json)",
    )
    return p.parse_args()


def daterange(start: dt.date, end: dt.date):
    d = start
    while d <= end:
        yield d
        d += dt.timedelta(days=1)


def random_event(day: dt.date) -> Dict:
    """Generate one random device event with timestamp on a given day."""
    sec = random.randint(0, 24 * 3600 - 1)
    t = dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc) + dt.timedelta(seconds=sec)
    return {
        "type": random.choice(DEVICE_TYPES),
        "state": random.choice(STATES),
        "timestamp": t.isoformat().replace("+00:00", "Z"),
    }


def generate_events(start_date: dt.date, end_date: dt.date, per_day: int) -> List[Dict]:
    events: List[Dict] = []
    for day in daterange(start_date, end_date):
        events.extend(random_event(day) for _ in range(per_day))
    # Keep output stable-ish: sort by timestamp
    events.sort(key=lambda e: e["timestamp"])
    return events


def post_payload(api_base: str, payload: Dict):
    ingest_url = f"{api_base.rstrip('/')}/ingest"
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        ingest_url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        body = resp.read().decode("utf-8", errors="replace")
        print(f"POST {ingest_url} -> {resp.status}\n{body}")


def main():
    args = parse_args()

    # Resolve dates
    today = dt.datetime.utcnow().date()
    start = dt.date.fromisoformat(args.start_date) if args.start_date else today
    end = dt.date.fromisoformat(args.end_date) if args.end_date else start
    if end < start:
        print("Error: --end-date must be >= --start-date", file=sys.stderr)
        sys.exit(2)
    if args.per_day <= 0:
        print("Error: --per-day must be a positive integer", file=sys.stderr)
        sys.exit(2)

    # Generate payload
    events = generate_events(start, end, args.per_day)
    payload = {"processed_devices": events}

    if args.dry_run:
        # Write to file
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        print(f"Wrote {len(events)} events to {args.output}")
        return

    # If not dry-run, require --api
    if not args.api:
        print("Error: --api is required when not using --dry-run", file=sys.stderr)
        sys.exit(2)

    # POST to API
    try:
        print(f"Sending {len(events)} events to {args.api} …")
        post_payload(args.api, payload)
    except Exception as e:
        print(f"POST failed: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    random.seed()  # different data each run
    main()
