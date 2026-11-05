# 01: Google Maps engine (study of gosom/google-maps-scraper)

**Source studied:** `github.com/gosom/google-maps-scraper` at commit `903b96d` (2026-10-21), shallow clone, plus its fetch library `gosom/scrapemate v1.4.0` (pinned in `go.mod:19`). We read the code only. Nothing was built, installed or run.
**Paths:** paths starting `gmaps/`, `grid/`, `runner/` etc. are in the scraper repo. Paths starting `scrapemate:` are in scrapemate.
**Purpose:** learn how it works so we can write LeadForge's own Python engine. We copy none of its code.

---

## 1. How a search runs

| Aspect | Browser mode (default) | "Fast mode" (beta, HTTP) |
|---|---|---|
| Fetcher | Playwright with images off (`runner/filerunner/filerunner.go:378-386`) | scrapemate "stealth" fetcher, `WithStealth("firefox")` (`filerunner.go:388`). This is azuretls with a spoofed **Firefox TLS fingerprint** (`scrapemate:adapters/fetchers/stealth/stealth.go:11,23`) |
| Seed URL | `https://www.google.com/maps/search/{q}` or `.../search/{q}/@{lat},{lon},{zoom}z`, plus `?hl={lang}` (`gmaps/job.go:50-60,76`). Full Maps URLs are taken as-is (`job.go:51-52`) | `https://maps.google.com/search?tbm=map&authuser=0&hl=..&q=..&pb=...` (`gmaps/searchjob.go:43,150-167`) |
| Result discovery | Waits for `div[role='feed']` (10 s). If missing, waits up to 5 s for a redirect to `/maps/place/` (only one result) (`job.go:228-257`). Scrolls the feed, then collects `div[role=feed] div[jsaction]>a` hrefs (`job.go:171`) | Parses the JSON body after dropping its first line (the `)]}'` guard) (`searchjob.go:97,133-144`). Listings are `data[0][1][1..]`, each business at `[14]` (`gmaps/multiple.go:21-39`) |
| Pagination | JS sets `feed.scrollTop = scrollHeight`, waits 500 ms on the first pass and 2000 ms after that, plus a growing extra wait (×1.5, max 2 s). Stops when `scrollHeight` stops changing or after `-depth` passes (default 10) (`job.go:320-394`, `runner/runner.go:114`) | No pagination. The `pb` string hard-codes `!7i20!8i0` (page size 20, offset 0). Viewport is forced to 600×800 (`searchjob.go:147-148,157`). The README says "up to 21 results" |
| Per-place fetch | Each href becomes a `PlaceJob` that opens the place page in the browser (`gmaps/place.go:185-243`) | None. Only listing fields are returned, filtered by Haversine radius and sorted by distance (`searchjob.go:115-119`, `gmaps/entry.go:1015-1049`) |
| Cookie wall | JS clicks a button in `form[action*="consent.google"]`, or any button whose text contains "reject", "decline" or "ablehnen" (`job.go:295-318`) | n/a |

**The ~120 result cap.** The code does not enforce it. It is Google's limit on how far the feed will scroll. The grid package (`grid/grid.go:2-4`) and the config (`runner/runner.go:90-91`) both name it as the reason grid mode exists. A single query tops out at about 120 places whatever `-depth` is set to.

## 2. How place data is extracted

1. Open the place URL with `?hl=` (`place.go:43`). A `/maps/place/../data=` segment is rewritten to `/_/` so URL normalisation does not break it (`place.go:64-86`).
2. Poll every 200 ms for up to 30 s with a script that reads `window.APP_INITIALIZATION_STATE[3]`. It walks every key, and for any array whose element **[6] or [5]** is a string starting with `)]}'`, it returns that string (`place.go:336-357`, loop `245-276`). On timeout it reloads once, so 2 attempts in all (`place.go:278-321`).
3. Remove the `)]}'` prefix (`place.go:313-315`), `json.Unmarshal` to `[]any`, and require `len >= 7`. **`darray = jd[6]`** (`entry.go:371-383`).
4. Read every field with `getNthElementAndCast[T](arr, i, j, k...)`. It walks nested indexes and returns the zero value on any out-of-range index, nil or type mismatch (`entry.go:859-904`). The whole parse also sits inside `recover()` (`entry.go:361-367`).

### Field → index path (place page, `darray = jd[6]` unless marked `jd`)

| Field | Path | Cite / notes |
|---|---|---|
| name | `[11]` | entry.go:392 |
| categories (first one is `category`) | `[13]` (string array) | entry.go:394-403 |
| address (one line) | `[18]` with the `"{title},"` prefix removed | entry.go:405-407 |
| address parts: borough / street / city / postal / state / country | `[183][1][0]` / `[1]` / `[3]` / `[4]` / `[5]` / `[6]` | entry.go:482-489 |
| plus_code | `[183][2][2][0]` | entry.go:412. Fast mode computes it with OLC from lat/lng instead (multiple.go:75) |
| website | `[7][0]`, `/url?q=` redirect unwrapped | entry.go:410, 992-1008 |
| phone | `[178][0][0]` | entry.go:411. Fast mode strips spaces |
| rating | `[4][7]` (float) | entry.go:413 |
| review count | `[4][8]` | entry.go:385 |
| reviews per star 1–5 | `[175][3][0..4]` | entry.go:521-527 |
| price range | `[4][2]` | entry.go:428 |
| lat / lng | `[9][2]` / `[9][3]` | entry.go:414-415 |
| data_id (`0x…:0x…`) | `[10]` | entry.go:429 |
| place_id (`ChIJ…`) | `[78]` | entry.go:430 |
| cid | **`jd[25][3][0][13][0][0][1]`** (root array, not darray) | entry.go:416 |
| canonical link | `[27]` | entry.go:391 |
| status (e.g. permanently closed) | `[34][4][4]`, falling back to `[88][0]` | entry.go:417-422. Comment says the old path "went dead ~2026-07" |
| opening hours | new: `[203][0][i]` → day `[0]`, slots `[3][k][0]`. Old: `[34][1][i]` → day `[0]`, times `[1]` | entry.go:744-806. "new structure (Nov 2025)" |
| popular times | `[84][0][i]` → day number `[0]` (1 = Mon), hours `[1][k]` = `[hour, busyness]` | entry.go:808-857 |
| description | `[32][1][1]` | entry.go:424 |
| timezone | `[30]` | entry.go:427 |
| thumbnail | `[72][0][1][6][0]` | entry.go:426 |
| images | `[171][0][i]` → url `[3][0][6][0]`, label `[2]`. Street View panoid is pulled out with a regex | entry.go:432-448, 968-979 |
| owner | name `[57][1]`, id `[57][2]`, link built as `/maps/contrib/{id}` | entry.go:473-480 |
| reservations | `[46][i]` → link `[0]`, source `[1]` | entry.go:450-454 |
| order online | `[75][0][1][2]`, falling back to `[75][0][0][2]` → link `[1][2][0]`, source `[0][0]` | entry.go:456-466 |
| menu | link `[38][0]`, source `[38][1]` | entry.go:468-471 |
| reviews link | `[4][3][0]` | entry.go:425 |
| about / attributes | `[100][1][i]` → id `[0]`, name `[1]`, options `[2][j]` → name `[1]`, enabled `[2][1][0][0]==1`, values `[2][4][1][0][0][k][2 or 3]`. Credit cards come from `id=="payments"` | entry.go:491-519, 925-941 |
| inline reviews | `[175][9][0][0]`, falling back to `[175][9][0]` | entry.go:530-541 |
| review fields | author `[1][4][5][0]`, rating `[2][0][0]`, text `[2][15][0][0]`, time µs `[1][2]`, each with fallbacks | entry.go:546-717 |

**Fast-mode listing** (`item[14]`): the same paths for name, categories, website, rating, count, lat/lng, phone, hours, status, timezone and data_id. The address is `[2]` joined with commas (`multiple.go:39-75`). So the search listing and the place page share one schema, which matters for our "lite" mode below.

**Extra reviews** (`-extra-reviews`) call the RPC `https://www.google.com/maps/rpc/listugcposts?authuser=0&hl=en&pb=!1m6!1s{data_id}…!2m2!1i20!2s{token}…`. The fetch runs first inside the page (to reuse cookies), then over plain HTTP. Pages hold 20 reviews each, the next token is at `[1]` and the reviews at `[2]` (`gmaps/reviews.go:46-97,235-303`). If that fails, they fall back to DOM scraping with many CSS selectors (`reviews.go:462-800`).

## 3. Grid / bounding-box mode

| Item | Behaviour | Cite |
|---|---|---|
| Input | `-grid-bbox minLat,minLon,maxLat,maxLon`, `-grid-cell` in km (default 1.0), `-zoom` (default 15) | runner.go:126,146-147. grid.go:27-80 |
| Cell generation | Uniform grid. `latStep = km/111.32`. `lonStep = km/(111.32·cos(midLat))` using the box's middle latitude. Cell centres start half a step in from the edge | grid.go:101-120, 152-165 |
| One job per (query, cell) | `NewGmapJob(..., cell "lat,lon", zoom)` → `/maps/search/{q}/@lat,lon,{z}z` | runner/jobs.go:193-283 |
| Zoom | The same fixed zoom for every cell (comment says "use 14-16"). Not adaptive | jobs.go:189-191 |
| Clipping | None. The README says results are not clipped to the bbox | README §Grid |
| Dedupe | One shared in-memory `deduper`: an FNV-64 hash of the **place href**, checked before a PlaceJob is queued | job.go:184. deduper/hashmap.go |
| Restrictions | Grid cannot be combined with fast mode | filerunner.go:115 |

Weaknesses: 1 km cells at z15 (about 6 km of map visible) overlap heavily, so most searches return places already seen. Dedupe keys on href rather than data_id/place_id. The dedupe set is lost on restart. The Postgres `results` table has no unique key, so its `ON CONFLICT DO NOTHING` never fires (`postgres/resultwriter.go:91-109`, `scripts/migrations/0001…0003`).

## 4. Email extraction

| Item | Behaviour | Cite |
|---|---|---|
| Trigger | `-email`, and the website is not empty and does not contain `facebook`, `instragram` (typo in source, so Instagram is not actually skipped) or `twitter` | place.go:163. entry.go:203-221 |
| Pages | **Only the website URL** (one GET). No contact/about crawl, no robots.txt check | emailjob.go:26-41 |
| Method | 1) `a[href^='mailto:']` parsed with `go-emailaddress`. 2) If none found, `emailaddress.Find(body, false)` over the raw HTML (no MX/host validation) | emailjob.go:90-148 |
| Filters | Dedupe only. No junk filtering (e.g. `x@2x.png`, sentry or wix placeholders) | — |
| Retries / priority | `MaxRetries 0`, `PriorityHigh`. A failed fetch returns the entry without emails | emailjob.go:27-30, 81-83 |

## 5. Concurrency, rate limiting, proxies, retries, blocks, locale

| Concern | Behaviour | Cite |
|---|---|---|
| Concurrency | `-c`. Default is `min(NumCPU/2, 1)`, which always comes out ≤1 (a bug; they probably meant `max`) | runner.go:112 |
| Browser pool | `-browser-pool-size`, `-pages-per-browser`. Pages are reused 2×, browsers 200× | runner.go:148-149, 343-353. filerunner.go:392-397 |
| Rate limiting (scrape) | **None.** Speed is set only by concurrency and the scroll waits. The Postgres fixed-window limiter (`ratelimit/postgres/postgres.go:17`) throttles SaaS **API keys**, not Google traffic | — |
| Proxies | `-proxies` or `-proxies-file`. HTTP mode rotates round-robin on every request (`scrapemate:adapters/proxy/proxy.go:54-60`). Browser mode starts a local auth-proxy per upstream and assigns them to browser contexts (`scrapemate:adapters/fetchers/jshttp/jshttp.go:69-80`) | internal/proxyconfig |
| Retries | Jobs have `MaxRetries 3` (capped at 5). Anything other than 2xx counts as a failure. Backoff starts at 100 ms and doubles up to `MaxRetryDelay` (2 s). The `RefreshIP` policy is a TODO | job.go:63. place.go. `scrapemate:scrapemate.go:398-466`. scrapemate:job.go:179-188 |
| Block detection | **None.** No checks for `/sorry/`, CAPTCHA or "unusual traffic" anywhere in the repo. A block shows up only as missing feed or JSON → error → retry | grep, no hits |
| Locale | Only `hl=` on search and place URLs. No `gl=`. Review RPC is forced to `hl=en`. Default UA is a stale Chrome 91 string | job.go:76. reviews.go:256. scrapemate:jshttp.go:332-336 |
| Time budget (web) | `max(60, seeds·10·depth/50+120)` seconds, or MaxTime (at least 180 s). Exits after 3 min of inactivity | runner/webrunner/webrunner.go:223-235, 266 |

## 6. Job model, storage, API, UI

| Layer | Design | Cite |
|---|---|---|
| Job graph | `GmapJob` (search) → many `PlaceJob` → optional `EmailExtractJob`. Each job returns `(result, nextJobs)`. A seed/places counter (`exiter`) ends the run once all seeds and places are done | job.go:130-203. place.go:104-183. exiter/exiter.go |
| Postgres queue | `gmaps_jobs(id uuid, priority, payload_type 'search'|'place'|'email', payload bytea = Go gob, created_at, status 'new'|'queued')`. Claimed in batches with `UPDATE … WHERE id IN (SELECT … ORDER BY priority, created_at FOR UPDATE SKIP LOCKED) RETURNING` | postgres/provider.go:107-200. scripts/migrations/0001,0004 |
| Results | `results(id identity, data JSONB)`, written in batches | resultwriter.go:86-140. migration 0003 |
| Web mode | SQLite `jobs(id, name, status, data JSON, created_at, updated_at)`. Statuses are pending/working/ok/failed. JobData = keywords, lang, zoom, lat, lon, fast_mode, radius, depth, email, extra_reviews, max_time, proxies. The runner polls every 1 s and runs jobs **one after another**, writing results to `{data}/{id}.csv` | web/job.go:11-118. webrunner.go:93-135,154 |
| REST (web) | `POST/GET /api/v1/jobs`, `GET/DELETE /api/v1/jobs/{id}`, `GET /api/v1/jobs/{id}/download` (CSV), Redoc at `/api/docs` | web/web.go:79-131 |
| UI | Server-rendered Go templates (`index.html`, `job_rows.html`, `job_view.html`) with form fields that mirror JobData | web/static/templates. web.go:263-350 |
| SaaS mode | River queue (`river_job`), `scrape_results(job_id, keyword, results JSONB, result_count)`, chi API `/api/v1/{health,scrape,jobs,jobs/{job_id}}`, API keys, 3 attempts, 5-minute job timeout | migrations/2026012315…sql. api/api.go:39-50. rqueue/rqueue.go:64,108 |

## 7. Fragile points and how gosom handles them

| What breaks | Their mitigation |
|---|---|
| Positional array indexes in the JSON (hours moved to `[203]` in Nov 2025, status moved to `[88]` in Jul 2026, review paths changed) | Hand-written fallback paths, null-safe getters, `recover()`. Fixes ship as code changes after users report breakage |
| `APP_INITIALIZATION_STATE[3][*][6|5]` location | Scans every key and both indexes, 30 s poll, one reload |
| Feed DOM (`div[role=feed]`, `div[jsaction]>a`) | No fallback selector. The single-result redirect is detected by URL |
| Consent interstitial | Text-matching JS click, with English and German words only |
| `pb` protobuf-ish strings (fast mode, reviews RPC) | Hard-coded strings with a "Dec 2025" comment. DOM fallback for reviews only |
| Tests | Fixture JSON (`testdata/panic*.json`, `gmaps/testdata/review_*.json`) for parser tests. `raw.json`, which tests reference, is missing. No live canary |

---

## Design for LeadForge's own Maps engine (Python)

### Modules (`workers/leadforge_maps/`)

| Module | Responsibility |
|---|---|
| `jobs.py` | Takes jobs from a Redis queue (Laravel dispatches; Postgres `scrape_jobs` is the source of truth). States: `queued → running → paused_blocked → done/failed`. Publishes progress to Redis pub/sub for the Vue UI |
| `urls.py` | Builds search and place URLs (`/maps/search/{q}/@lat,lng,{z}z?hl=&gl=`) |
| `browser.py` | Async Playwright pool: N contexts, each with locale/`hl`/`gl` and timezone set, an honest recent Chromium UA, and images/fonts/media blocked through `route()`. Pages are recycled every K navigations |
| `search.py` | Scrolls the feed until it stops growing or shows "end of list". **Listens to `page.on("response")` for `/search?tbm=map` XHRs** and parses their listing arrays (`[0][1][i][14]`, the same schema as the place page). Falls back to feed anchors |
| `place.py` | Optional enrichment: opens the place page and pulls `APP_INITIALIZATION_STATE`. A DOM fallback is used only when JSON parsing fails |
| `parser/paths.py` + `parser/core.py` | Declarative path registry with fallbacks, type validators and regex/heuristic recovery |
| `grid.py` | Adaptive quadtree (below) |
| `dedupe.py` | Redis `SADD` on `data_id` (else `place_id`, else normalised name+lat/lng to 5 decimals), plus a Postgres `UNIQUE(data_id)` upsert |
| `emails.py` | httpx crawler (below) |
| `throttle.py` / `health.py` | Redis token bucket per egress IP, block detector, circuit breaker |
| `writer.py` | Batched upsert into `places` with `geography(Point)`, `pg_trgm` index on name, and a gzip copy of the raw payload |

### Browser vs HTTP strategy

- **Google traffic goes through a real browser only.** We will **not** copy gosom's fast mode, because its value comes from a spoofed Firefox TLS fingerprint (azuretls). That is fingerprint evasion, which our scope excludes. Calling `tbm=map` directly from httpx with an honest client is fragile and gains little.
- **Two tiers:** *Lite* mode builds each lead from search-listing XHR data alone: name, categories, address, phone, website, rating, count, lat/lng, hours, status, data_id. That is about 1 navigation per ~120 places. *Full* mode then opens place pages, but only for leads that pass the user's filters (e.g. has a website, no email yet). We expect 10–20× fewer Google requests than gosom's visit-every-place approach.
- **httpx (no browser) for business websites** in email and social extraction.

### Parser: fallbacks plus a breakage-detecting fixture

- `FIELD_PATHS = {"phone": [(178,0,0)], "hours": [(203,0),(34,1)], "status": [(34,4,4),(88,0)], ...}`. `pluck(arr, *paths, type=str, validate=...)` returns the first match that passes validation.
- Validators and heuristics: lat in [-90, 90] with `[9]` shaped like `[None, None, lat, lng]`. place_id matches `^ChIJ[\w-]{20,}$`. data_id matches `0x[0-9a-f]+:0x[0-9a-f]+`. cid = int(second hex half of data_id) as a cross-check. phone is checked with `phonenumbers`. If a primary path fails, **recursive scan** the tree for strings or shapes that match the validator and log `parser.heuristic_hit{field}`.
- DOM fallback selectors are kept in config, not code (candidates to verify against fixtures: `h1`, `[data-item-id="address"]`, `[data-item-id^="phone:tel:"]`, `a[data-item-id="authority"]`).
- Every row stores `parser_version` and the raw payload, so a parser fix can **re-parse stored data without scraping again**.
- **Fixtures:** `tests/fixtures/maps/{listing,place}_*.json.gz`, 8–10 real captures (different countries and categories, with and without hours, a closed business), each paired with `expected.yaml`. Pytest checks that every core field matches. A schema-shape test records the type signature (list length and type at each indexed node) and diffs it.
- **Live canary** (a scheduled worker job, daily): scrape 3 stable public places, compare fill rates per field against a baseline, and alert the Laravel admin (and refresh fixtures) if any core field falls below 90%.

### Grid algorithm (adaptive quadtree)

1. Start from the bbox (or a geocoded city polygon clipped with PostGIS). Choose the initial zoom so the viewport roughly covers the cell. At a 1280 px viewport, the equatorial width is about 24 km at z13, 12 km at z14, 6 km at z15, 3 km at z16 and 1.5 km at z17, all times cos(lat).
2. Search the cell centre. If results are **≥ ~100 (near the cap)** and the cell is above the minimum size (≈ 400 m), split into 4 children at zoom+1. Otherwise mark the cell done.
3. Drop results whose lat/lng fall outside the requested polygon (`ST_Covers`), which fixes gosom's lack of clipping. Dedupe on data_id across all cells.
4. Persist cell state (`grid_cells` table) so jobs can resume, and use PostGIS to skip cells already covered by a recent job with the same query.

### Throughput estimates (one worker, 4 browser contexts, polite)

| Mode | Unit cost | Estimate |
|---|---|---|
| Lite (listing only) | ~20–40 s per query/cell for ~120 places | ~150–300 new places/min before the throttle. With the polite budget (≤1 navigation per 3–5 s per IP) this falls to **~60–120 places/min** |
| Full (place page) | ~2.5–4 s per place, images blocked | ~40–80 places/min. Compare gosom's README figure of ~120/min at `-c 8` |
| Emails (httpx) | 1–4 GETs per site, at most 1 req/s per domain | ~200–400 sites/min with async concurrency of 50 |

These are planning numbers. We will measure them in the first spike and log per-stage timings.

### Block-handling policy (back off, never bypass)

- **Detect:** redirect to `/sorry/` or `consent` loops, HTTP 429/403/503, a reCAPTCHA iframe, "unusual traffic" text, the feed missing on 3 straight searches, or `APP_INITIALIZATION_STATE` empty on more than 30% of the last 20 pages.
- **Respond:** stop that egress IP's worker at once (circuit OPEN), move the job to `paused_blocked`, and back off 15 min → 1 h → 6 h (with jitter). Then send a single probe request (HALF-OPEN) before resuming at half rate. Show the state and the next retry time in the UI.
- **Never:** solve or outsource CAPTCHAs, spoof TLS fingerprints, use stealth plugins, rotate proxies to escape a block, or sign in. Consent banners are answered with the privacy-preserving "Reject all" choice. Proxies, if used at all, are static egress IPs we own for capacity only, and a block on one IP pauses the job rather than hopping to another IP.
- **Always:** a global per-IP token bucket with random 1.5–4 s jitter between navigations, a daily cap on navigations per IP, `hl`/`gl` set to match the target country, and caching (do not scrape the same `data_id` again within N days unless asked).

### Email crawler (improves on gosom)

| Step | What we do |
|---|---|
| Pages | Homepage, then up to 3 same-domain links matching `contact\|about\|impressum\|kontakt\|team`. Check robots.txt first |
| Sources | `mailto:` links, JSON-LD `email`, and a regex over visible text after decoding `[at]`/`(dot)` and Cloudflare `data-cfemail` |
| Drop | Image or asset extensions, placeholders (`example.com`, `sentry`, `wixpress`), TLDs not on the public suffix list |
| Score | Same domain as the website, role (`info@`) vs personal, MX record exists (cached DNS). Keep the source URL as evidence |
