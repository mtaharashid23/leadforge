"""Download one country of Foursquare OS Places (Apache-2.0, gated on Hugging Face) to data/fsq/<CC>.parquet.

Used by `scripts/fsq_extract.py` and automatically by the `fsq.area` job the first time a country is
searched (or when its extract is older than FSQ_MAX_AGE_DAYS). The token comes from HF_TOKEN in the
environment and is never logged or written to disk.
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable
from pathlib import Path

import httpx

from leadforge.common.http import USER_AGENT
from leadforge.connectors.fsq.query import COLUMNS, DATA_DIR

DATASET = "foursquare/fsq-os-places"
FALLBACK_RELEASE = "2026-10-15"
MAX_AGE_DAYS = int(os.environ.get("FSQ_MAX_AGE_DAYS", "45"))


class ExtractError(RuntimeError):
    pass


def token() -> str | None:
    return (os.environ.get("HF_TOKEN") or "").strip() or None


def latest_release(hf_token: str, transport: httpx.BaseTransport | None = None) -> str:
    """Newest `release/dt=YYYY-MM-DD` folder of the dataset; falls back to a known release."""
    try:
        with httpx.Client(timeout=20, headers={"User-Agent": USER_AGENT, "Authorization": f"Bearer {hf_token}"},
                          transport=transport) as c:
            resp = c.get(f"https://huggingface.co/api/datasets/{DATASET}/tree/main/release")
            resp.raise_for_status()
            dates = sorted(e["path"].split("dt=")[-1] for e in resp.json() if "dt=" in e.get("path", ""))
            return dates[-1] if dates else FALLBACK_RELEASE
    except (httpx.HTTPError, ValueError, KeyError):
        return FALLBACK_RELEASE


def is_stale(path: Path, max_age_days: int = MAX_AGE_DAYS) -> bool:
    """Missing, older than the refresh age, or made before a column LeadForge now reads (e.g. date_created)."""
    if not path.is_file() or (time.time() - path.stat().st_mtime) > max_age_days * 86400:
        return True
    from leadforge.connectors.fsq.query import columns_of

    return not set(COLUMNS) <= columns_of(path)


def download(country: str, hf_token: str, release: str | None = None, *, keepalive: Callable[[], None] | None = None,
             keepalive_every_s: float = 20.0) -> tuple[Path, int, str]:
    """Write data/fsq/<CC>.parquet (open places only, LeadForge columns). Returns (path, rows, release).
    `keepalive` is called every few seconds while DuckDB downloads, e.g. to extend a job lease."""
    import duckdb

    cc = country.upper()
    if len(cc) != 2 or not cc.isalpha():
        raise ExtractError("country must be a 2-letter code")
    release = release or latest_release(hf_token)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    out = DATA_DIR / f"{cc}.parquet"
    tmp = out.with_suffix(".parquet.part")
    src = f"hf://datasets/{DATASET}/release/dt={release}/places/parquet/*.parquet"
    result: dict = {}

    def work() -> None:
        try:
            con = duckdb.connect()
            con.execute("INSTALL httpfs; LOAD httpfs;")
            con.execute("CREATE SECRET hf (TYPE HUGGINGFACE, TOKEN ?)", [hf_token])
            con.execute(
                f"COPY (SELECT {', '.join(COLUMNS)} FROM read_parquet(?) WHERE country = ? AND date_closed IS NULL) "
                f"TO '{tmp.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)",
                [src, cc],
            )
            result["rows"] = con.execute("SELECT count(*) FROM read_parquet(?)", [str(tmp)]).fetchone()[0]
            con.close()
        except Exception as exc:  # noqa: BLE001 - surfaced to the caller below, without the token
            result["error"] = f"{type(exc).__name__}: {str(exc)[:200]}".replace(hf_token, "<token>")

    t = threading.Thread(target=work, daemon=True)
    t.start()
    while t.is_alive():
        t.join(keepalive_every_s)
        if t.is_alive() and keepalive:
            keepalive()
    if "error" in result:
        tmp.unlink(missing_ok=True)
        raise ExtractError(result["error"])
    tmp.replace(out)
    return out, int(result["rows"]), release
