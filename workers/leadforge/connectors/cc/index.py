"""Query the Common Crawl columnar URL index (free, CC terms of use) for one country's domains.

The index is ~300 parquet files per monthly crawl, each holding a range of SURT keys (reversed host, so
"pk,com,shop)/..."). A one-time map of each file's row-group ranges (footers only, ~30 s, cached per
crawl) lets a search read just the row groups of its country TLD, over HTTP range requests. Nothing is
bulk-downloaded; a search that would read more than MAX_BYTES is skipped with a note instead.
"""

from __future__ import annotations

import gzip
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

from leadforge.common.http import USER_AGENT
from leadforge.common.terms import FILLER

COLLINFO = "https://index.commoncrawl.org/collinfo.json"
DATA = "https://data.commoncrawl.org/"
DATA_DIR = Path(os.environ.get("CC_DATA_DIR", Path(__file__).resolve().parents[3] / "data" / "cc"))
MAX_BYTES = 1_000_000_000  # above this a search asks the user first (plan rule), so it is skipped here
COLUMNS = ("url_surtkey", "url_host_registered_domain", "url_host_name", "url_path", "fetch_status", "url")
_TLD_ALIAS = {"gb": "uk"}
_NO_COUNTRY_TLD = {"us"}  # US businesses live on .com, ~45% of the index: not searchable by country
_SUFFIX = re.compile(r"(?:ies|ing|ed|es|s|y)$")


def tld_prefix(country: str | None) -> str | None:
    cc = (country or "").lower()
    if len(cc) != 2 or not cc.isalpha() or cc in _NO_COUNTRY_TLD:
        return None
    return f"{_TLD_ALIAS.get(cc, cc)},"


def _end(prefix: str) -> str:
    return prefix[:-1] + chr(ord(prefix[-1]) + 1)  # "pk," -> "pk-": every key starting with "pk," sorts below it


def url_terms(keywords: list[str]) -> list[str]:
    """What a business URL contains: "dental clinic" -> dentalclinic, dental-clinic, dental, clinic (minus filler),
    with simple stems so "embroidery" also finds "embroidered"."""
    out: list[str] = []
    for k in keywords:
        words = re.findall(r"[a-z0-9]+", (k or "").lower())
        if not words:
            continue
        cands = ["".join(words), "-".join(words)] if len(words) > 1 else []
        cands += [_SUFFIX.sub("", w) if len(w) > 6 else w for w in words if len(w) >= 4 and w not in FILLER]
        out += [c for c in cands if len(c) >= 4 and c not in out]
    return out


def plan(ranges: list[dict], prefix: str) -> tuple[list[str], int]:
    """Files with row groups overlapping the prefix, and the bytes those row groups' columns weigh."""
    end = _end(prefix)
    files, total = [], 0
    for f in ranges:
        hit = [g for g in f["groups"] if g["lo"] < end and g["hi"] >= prefix]
        if hit:
            files.append(f["url"])
            total += sum(g["bytes"] for g in hit)
    return files, total


def candidates(files: list[str], prefix: str, keywords: list[str], limit: int = 30) -> list[dict]:
    """Domains in the TLD whose host or a crawled page path carries a niche word, best first: a niche word in
    the domain name beats many matching product pages (online stores)."""
    import duckdb

    terms = url_terms(keywords)
    if not terms or not files:
        return []
    host_like = " OR ".join(["url_host_name ILIKE ?"] * len(terms))
    path_like = " OR ".join(["url_path ILIKE ?"] * len(terms))
    pats = [f"%{t}%" for t in terms]
    con = duckdb.connect(database=":memory:")
    try:
        if any(f.startswith("http") for f in files):
            con.execute("INSTALL httpfs; LOAD httpfs;")
        rows = con.execute(
            f"""SELECT url_host_registered_domain AS domain, bool_or({host_like}) AS host_match, count(*) AS pages,
                       arg_min(url, length(url)) AS sample
                  FROM read_parquet(?)
                 WHERE url_surtkey >= ? AND url_surtkey < ? AND fetch_status = 200
                   AND url_host_registered_domain IS NOT NULL AND (({host_like}) OR ({path_like}))
                 GROUP BY 1 ORDER BY host_match DESC, pages DESC LIMIT ?""",
            [*pats, files, prefix, _end(prefix), *pats, *pats, limit],
        ).fetchall()
    finally:
        con.close()
    return [{"domain": r[0], "host_match": bool(r[1]), "pages": int(r[2]), "sample": r[3]} for r in rows]


def latest_crawl(*, transport: httpx.BaseTransport | None = None) -> str:
    with httpx.Client(transport=transport, timeout=30, headers={"User-Agent": USER_AGENT}) as c:
        return c.get(COLLINFO).json()[0]["id"]


def _index_files(crawl: str) -> list[str]:
    with httpx.Client(timeout=60, headers={"User-Agent": USER_AGENT}) as c:
        raw = c.get(f"{DATA}crawl-data/{crawl}/cc-index-table.paths.gz").content
    return [DATA + p for p in gzip.decompress(raw).decode().split() if "/subset=warc/" in p]


def _file_groups(url: str) -> dict:
    import duckdb

    con = duckdb.connect(database=":memory:")
    try:
        con.execute("LOAD httpfs;")
        rows = con.execute(
            """SELECT row_group_id, path_in_schema, stats_min_value, stats_max_value, total_compressed_size
                 FROM parquet_metadata(?) WHERE path_in_schema IN ?""", [url, list(COLUMNS)]).fetchall()
    finally:
        con.close()
    groups: dict[int, dict] = {}
    for rg, col, lo, hi, size in rows:
        g = groups.setdefault(rg, {"lo": "", "hi": "", "bytes": 0})
        g["bytes"] += int(size or 0)
        if col == "url_surtkey":
            g["lo"], g["hi"] = lo or "", hi or ""
    return {"url": url, "groups": [groups[k] for k in sorted(groups)]}


def load_ranges(crawl: str, *, keepalive=None) -> list[dict]:
    """Row-group SURT ranges of every index file of one crawl (built once from footers, then cached)."""
    path = DATA_DIR / f"{crawl}.ranges.json"
    if path.is_file():
        return json.loads(path.read_text())
    import duckdb

    duckdb.connect(database=":memory:").execute("INSTALL httpfs;")
    files = _index_files(crawl)
    out: list[dict] = []
    with ThreadPoolExecutor(16) as ex:
        for i, f in enumerate(ex.map(_file_groups, files)):
            out.append(f)
            if keepalive and i % 20 == 19:
                keepalive()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    tmp.write_text(json.dumps(out))
    tmp.replace(path)
    return out
