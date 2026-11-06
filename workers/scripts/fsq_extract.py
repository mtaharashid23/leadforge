"""Download one country of Foursquare OS Places (Apache-2.0) into data/fsq/<CC>.parquet.

The dataset is gated on Hugging Face: make a free account, accept the terms on
https://huggingface.co/datasets/foursquare/fsq-os-places, create a read token, then run inside the worker:

    HF_TOKEN=hf_xxx python scripts/fsq_extract.py PK [--release 2026-01-12]

Only open places (no date_closed) and the columns LeadForge uses are kept. The token is read from the
environment and never written anywhere.
"""

from __future__ import annotations

import argparse
import os
import sys
import time

import duckdb

from leadforge.connectors.fsq.query import COLUMNS, DATA_DIR

DEFAULT_RELEASE = "2026-10-15"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("country", help="ISO 3166-1 alpha-2 code, e.g. PK")
    ap.add_argument("--release", default=os.environ.get("FSQ_RELEASE", DEFAULT_RELEASE))
    args = ap.parse_args()
    token = os.environ.get("HF_TOKEN")
    if not token:
        print("HF_TOKEN is not set (free Hugging Face read token; accept the dataset terms first).", file=sys.stderr)
        return 2
    cc = args.country.upper()
    if len(cc) != 2 or not cc.isalpha():
        print("country must be a 2-letter code", file=sys.stderr)
        return 2
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    out = DATA_DIR / f"{cc}.parquet"
    tmp = out.with_suffix(".parquet.part")
    src = f"hf://datasets/foursquare/fsq-os-places/release/dt={args.release}/places/parquet/*.parquet"

    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs;")
    con.execute("CREATE SECRET hf (TYPE HUGGINGFACE, TOKEN ?)", [token])
    started = time.time()
    con.execute(
        f"COPY (SELECT {', '.join(COLUMNS)} FROM read_parquet(?) WHERE country = ? AND date_closed IS NULL) "
        f"TO '{tmp.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)",
        [src, cc],
    )
    rows = con.execute("SELECT count(*) FROM read_parquet(?)", [str(tmp)]).fetchone()[0]
    tmp.replace(out)
    print(f"{cc}: {rows} open places -> {out} in {time.time() - started:.0f}s (release {args.release})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
