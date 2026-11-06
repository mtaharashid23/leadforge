"""Download one country of Foursquare OS Places into data/fsq/<CC>.parquet.

Searches download a missing country automatically; use this to pre-load or refresh one by hand:

    python scripts/fsq_extract.py AE [--release 2026-10-15]

Needs HF_TOKEN (free Hugging Face read token, dataset terms accepted) in the environment.
"""

from __future__ import annotations

import argparse
import sys
import time

from leadforge.connectors.fsq import extract


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("country", help="ISO 3166-1 alpha-2 code, e.g. PK")
    ap.add_argument("--release", default=None, help="release date (default: newest on Hugging Face)")
    args = ap.parse_args()
    tok = extract.token()
    if not tok:
        print("HF_TOKEN is not set (free Hugging Face read token; accept the dataset terms first).", file=sys.stderr)
        return 2
    started = time.time()
    try:
        path, rows, release = extract.download(args.country, tok, args.release, keepalive=lambda: print(".", end="", flush=True))
    except extract.ExtractError as exc:
        print(f"\nfailed: {exc}", file=sys.stderr)
        return 1
    print(f"\n{args.country.upper()}: {rows} open places -> {path} in {time.time() - started:.0f}s (release {release})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
