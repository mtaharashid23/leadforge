"""Download Geofabrik extracts (+ border .poly) for our own Overpass and write data/osm/regions.json.

Called by `php artisan leadforge:osm-regions`, which then rebuilds the Overpass database from the files.

    python scripts/osm_regions.py asia/pakistan asia/gcc-states europe/great-britain

Region ids are Geofabrik paths (see https://download.geofabrik.de). Files: data/osm/<slug>.osm.pbf + .poly.
Extracts no longer listed are deleted so the next rebuild only contains the requested regions.
"""

from __future__ import annotations

import json
import re
import sys
import time
from datetime import datetime, timezone

import httpx

from leadforge.common.http import USER_AGENT
from leadforge.connectors.osm.regions import MANIFEST, OSM_DIR, parse_poly

BASE = "https://download.geofabrik.de"


def slug(region: str) -> str:
    return region.strip("/").replace("/", "_")


def fetch(client: httpx.Client, url: str, dest) -> int:
    tmp = dest.with_suffix(dest.suffix + ".part")
    with client.stream("GET", url) as resp:
        if resp.status_code == 404:
            raise SystemExit(f"not found on Geofabrik: {url} (check the region id)")
        resp.raise_for_status()
        size = 0
        with open(tmp, "wb") as fh:
            for chunk in resp.iter_bytes(1 << 20):
                fh.write(chunk)
                size += len(chunk)
    tmp.replace(dest)
    return size


def main() -> int:
    regions = [r.strip().strip("/").lower() for r in sys.argv[1:] if r.strip()]
    if not regions or any(not re.fullmatch(r"[a-z0-9\-]+(/[a-z0-9\-]+){0,3}", r) for r in regions):
        print("usage: osm_regions.py <geofabrik-region> [...], e.g. asia/pakistan asia/gcc-states", file=sys.stderr)
        return 2
    OSM_DIR.mkdir(parents=True, exist_ok=True)
    manifest = []
    with httpx.Client(timeout=httpx.Timeout(60, read=300), headers={"User-Agent": USER_AGENT}, follow_redirects=True) as client:
        for region in regions:
            s = slug(region)
            started = time.time()
            poly_size = fetch(client, f"{BASE}/{region}.poly", OSM_DIR / f"{s}.poly")
            parse_poly((OSM_DIR / f"{s}.poly").read_text(encoding="utf-8"))  # fail early on a bad border file
            pbf_size = fetch(client, f"{BASE}/{region}-latest.osm.pbf", OSM_DIR / f"{s}.osm.pbf")
            print(f"{region}: {pbf_size / 1e6:.0f} MB extract + border ({poly_size} B) in {time.time() - started:.0f}s")
            manifest.append({"id": region, "pbf": f"{s}.osm.pbf", "poly": f"{s}.poly",
                             "downloaded_at": datetime.now(timezone.utc).isoformat()})
    keep = {m["pbf"] for m in manifest} | {m["poly"] for m in manifest}
    for f in OSM_DIR.iterdir():
        if f.suffix in (".pbf", ".poly") and f.name not in keep:
            f.unlink()
    (OSM_DIR / MANIFEST).write_text(json.dumps({"regions": manifest}, indent=1), encoding="utf-8")
    print(f"{len(manifest)} region(s) ready in {OSM_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
