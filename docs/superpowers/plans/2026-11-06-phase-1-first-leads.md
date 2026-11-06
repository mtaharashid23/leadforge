# Phase 1 — First Real Leads Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (skills/subagent-driven-development/subagent-driven-development.md) (recommended) or superpowers:executing-plans (skills/executing-plans/executing-plans.md) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A user picks a niche and an area on a map; LeadForge pulls businesses from its own Google Maps engine and OpenStreetMap, merges them into one record per business, crawls each website for contacts, scores them, and shows an exportable leads table.

**Architecture:** A `leads` search creates a `search.orchestrate` job. The orchestrator fans out `maps.cell` jobs (adaptive quadtree, one per cell × query) and one `osm.area` job. Each discovery job writes raw `source_records`, then the resolver upserts `businesses` (exact match: Google id → OSM id → domain → E.164 phone) and enqueues one `enrich.site` job per new business with a website. A search is done when it has no queued/running jobs left. Laravel serves the leads API, export and suppression; Vue adds the search wizard, leads table and lead drawer.

**Tech Stack:** Phase 0 stack + Playwright (Chromium) and httpx/phonenumbers/tldextract in workers; Leaflet in the SPA; openspout for XLSX.

**Spec:** [docs/LEADFORGE-ARCHITECTURE.md](../../LEADFORGE-ARCHITECTURE.md) — §4 (connectors), §5 (Maps engine), §6, §7 (stages 1–4), §9 (cascade steps 1–3), §10 (basic score), §11, §15, §19 Phase 1, §23.5–23.8, §28. Research: research/01, 03, 05.

## Global Constraints

- Everything from the Phase 0 plan's Global Constraints still holds (PHP 8.3, Laravel migrations own DDL, `workspace_id` server-stamped, `can:` gate per route, no GPL deps).
- Google traffic only through a real browser (Playwright Chromium, honest UA). **Never** spoof fingerprints, solve CAPTCHAs, use stealth plugins, or rotate IPs to escape a block. On a block signal (`/sorry/`, reCAPTCHA, HTTP 429/403, "unusual traffic", 3 empty result lists in a row): stop, mark the cell `blocked`, back off; do not retry the same session.
- Maps politeness: one browser per worker, 1.5–4 s random wait between navigations, images/fonts/media blocked, `hl`/`gl` from the search's country.
- Overpass: public endpoint `https://overpass-api.de/api/interpreter`, identifiable User-Agent `LeadForge/0.1 (+self-hosted lead research)`, one query per `osm.area` job, timeout 60 s. Store OSM attribution `© OpenStreetMap contributors (ODbL)` on records.
- Crawler: robots.txt respected, max 1 request/s per host, max 4 pages per site, 2 MB per page, 10 s timeout, public IPs only (SSRF guard), User-Agent as above.
- Every business field keeps `{source, at}` in `businesses.provenance`.
- `source_records` is a shared cache (no `workspace_id`); everything from `businesses` down is per-workspace.
- WhatsApp only from links the business publishes (`wa.me`, `api.whatsapp.com`), never by probing numbers.
- UI: §28 quality bar (desktop + 375 px, dark + light, loading/empty/error, keyboard, clean console).

## Rulings (my calls, no AI yet in Phase 1)

- Area = circle (centre + radius km) picked on a Leaflet map; a search box geocodes place names through public Nominatim (1 request per user search, User-Agent set). Polygons come later.
- Niche = free-text keywords (comma separated, max 5) plus a few built-in presets that map to OSM tags. AI query expansion is Phase 3.
- Exact-match dedupe only (fuzzy + review queue is Phase 2).
- Score v0 (0–100): reachability 40 (email 25, phone 10, WhatsApp 5), website 15, rating/review evidence 25, niche keyword match 20. Stored with breakdown; recomputed after enrichment.

## Review Focus

1. A Maps cell that hits the 20-result cap splits into 4 children until min size 250 m; a cell at min size never splits again (Task 3 `test_split_stops_at_min_size`).
2. Google layout drift: a listing missing the primary phone path still yields the business without a phone, never a crash or a wrong field (Task 3 `test_missing_paths_yield_none`).
3. The same business found by Maps and OSM becomes one lead with both sources (Task 6 `test_maps_and_osm_merge_on_phone`).
4. A crawl of a site that blocks robots, times out, or redirects to a private IP records the reason and the lead still completes (Task 5 tests).
5. Suppressed domains/emails/phones never appear in exports and suppressed leads are hidden by default (Task 7 `test_export_excludes_suppressed`).

---

### Task 1: Shared worker deps + contracts

**Files:** Modify `workers/pyproject.toml`, `workers/Dockerfile`, `contracts/job-types.json`. Create `workers/leadforge/common/{__init__,models,http}.py`.

**Interfaces (produced):**
- `common/models.py` → `@dataclass SourceRecord(source: str, source_id: str, name: str, categories: list[str], address: str|None, lat: float|None, lng: float|None, phone_raw: str|None, website: str|None, email: str|None, rating: float|None, review_count: int|None, extra: dict, raw: Any|None)`; `source` ∈ `google_maps | osm`.
- `common/http.py` → `USER_AGENT`, `is_public_host(host: str) -> bool` (DNS-resolves; rejects private, loopback, link-local, reserved), `class Blocked(Exception)`.
- Deps: `playwright>=1.48`, `httpx>=0.27`, `phonenumbers>=8.13`, `tldextract>=5`, `selectolax>=0.3` (HTML parsing, MIT). Dockerfile runs `playwright install --with-deps chromium`.
- Job types added: `search.orchestrate {search_id}`, `maps.cell {search_id, query, lat, lng, zoom, size_m, depth, cell_id}`, `osm.area {search_id}`, `enrich.site {search_id, business_id}`.

- [ ] Write files; `docker compose --profile worker build worker` succeeds; existing pytest suite still passes.

### Task 2 (parallel): OSM connector

**Files:** Create `workers/leadforge/connectors/osm/{__init__,tags,overpass}.py`, `workers/tests/osm/test_overpass.py`, `workers/tests/fixtures/osm/*.json`.

**Interfaces:** `tags.tags_for(keywords: list[str]) -> list[tuple[str, str]]` (preset map: dentist, restaurant, cafe, salon/hairdresser, clinic/doctor, pharmacy, real estate, lawyer, gym, hotel, bakery, embroidery/tailor, printing, school, car repair …); `overpass.build_query(keywords, tags, lat, lng, radius_m) -> str` (nodes+ways+relations with `around:`, tag filters OR case-insensitive `name~` keyword regex, `out center tags;`); `overpass.parse(data: dict) -> list[SourceRecord]` (`source_id` = `node/123`, phone from `phone|contact:phone`, website from `website|contact:website|url`, email from `email|contact:email`, address from `addr:*`, lat/lng from node or `center`; skip unnamed); `overpass.fetch(query: str) -> dict` (httpx POST, UA, 60 s; 429/504 → raise `Blocked`).

- [ ] Tests first (`test_tags_for_presets_and_unknown`, `test_build_query_escapes_regex_and_includes_tags`, `test_parse_node_way_and_contact_tags`, `test_parse_skips_unnamed`, `test_fetch_429_raises_blocked` via httpx MockTransport) → red → implement → green.

### Task 3 (parallel): Google Maps engine

**Files:** Create `workers/leadforge/connectors/maps/{__init__,paths,parser,grid,engine}.py`, `workers/tests/maps/{test_parser,test_grid}.py`, `workers/tests/fixtures/maps/search_*.json.gz`.

**Interfaces:**
- `parser.parse_search_response(body: str) -> list[SourceRecord]` — strips `)]}'`, walks `d[64][i][1]` (skip entries whose `[1]` is null = ads), fields via `paths.FIELD_PATHS` with validators and fallbacks (spec §5.2); `source_id` = data id `0x…:0x…` (fallback place_id); `extra` holds `place_id`, `data_id`, `cid`, `hours`, `plus_code`. Also `parser.PARSER_VERSION = "maps-2026-11"`.
- `grid.Cell(lat, lng, zoom, size_m, depth)`; `grid.initial_cells(lat, lng, radius_km) -> list[Cell]` (square tiling of the circle's bbox at ≈2 km cells, dropping cells fully outside the circle); `grid.split(cell) -> list[Cell]` (4 children, zoom+1, half size) returning `[]` when `size_m/2 < 250`; `grid.zoom_for(size_m, lat) -> int`; `grid.inside(lat, lng, centre_lat, centre_lng, radius_km) -> bool` (haversine).
- `engine.MapsEngine(hl: str, gl: str)` context manager owning one Playwright Chromium; `engine.search(query: str, cell: Cell) -> MapsResult(records: list[SourceRecord], capped: bool, blocked: bool, reason: str|None)`; loads `https://www.google.com/maps/search/{quote(query)}/@{lat},{lng},{zoom}z?hl={hl}&gl={gl}`, captures the `/search?tbm=map` response via `page.on("response")` (wait ≤ 12 s), rejects consent with the most privacy-preserving option if shown, applies block detection, sleeps the politeness jitter. `capped = len(records) >= 20`.
- Fixture: capture 2 real search responses once (different queries/countries) with a throwaway script, gzip them, and write `expected` assertions in tests. Low volume, no retries on block.

- [ ] Tests first (`test_parses_core_fields_from_fixture`, `test_skips_ad_entries`, `test_missing_paths_yield_none`, `test_initial_cells_cover_circle`, `test_split_halves_and_increments_zoom`, `test_split_stops_at_min_size`, `test_inside_haversine`) → red → implement → green. Engine is exercised by one manual smoke run (documented in the task report), not in CI.

### Task 4 (parallel): Website crawler + extractor

**Files:** Create `workers/leadforge/enrich/{__init__,crawl,extract,robots}.py`, `workers/tests/enrich/{test_extract,test_crawl}.py`, `workers/tests/fixtures/html/*.html`.

**Interfaces:**
- `extract.extract(html: str, base_url: str, region: str|None) -> Extracted(emails: set[str], phones: set[str] (E.164), whatsapp: set[str] (E.164), socials: dict[str, str], jsonld: list[dict], contact_links: list[str])` — mailto, visible-text regex after `[at]/(at)/[dot]` de-obfuscation, Cloudflare `data-cfemail` XOR decode, JSON-LD `email/telephone/sameAs`, `tel:` links + `phonenumbers.PhoneNumberMatcher(region)`, `wa.me/<n>` and `api.whatsapp.com/send?phone=`, socials (facebook, instagram, linkedin, x/twitter, tiktok, youtube; ignore share/intent links). Drop emails with asset extensions, `example.`, `sentry`, `wixpress`, `@2x`.
- `crawl.crawl_site(url: str, region: str|None) -> CrawlResult(pages: list[str], extracted: Extracted, status: Literal["ok","robots_disallowed","unreachable","blocked","not_html"], final_url: str|None)` — homepage then up to 3 same-site links matching `contact|about|team|impressum|kontakt|imprint|support`; robots via `robots.allowed(url)` (cached per host); `is_public_host` on every hop including redirects; 1 req/s per host; merges extraction across pages.

- [ ] Tests first (`test_mailto_and_obfuscated`, `test_cfemail_decode`, `test_jsonld_contacts`, `test_phone_e164_with_region`, `test_whatsapp_links`, `test_socials_ignore_share_links`, `test_drops_asset_like_emails`, `test_crawl_follows_contact_page` (MockTransport), `test_crawl_respects_robots`, `test_crawl_rejects_private_redirect`, `test_crawl_unreachable_status`) → red → implement → green.

### Task 5: Schema + leads API (Laravel)

**Files:** migrations `create_source_records_table`, `create_businesses_tables` (businesses, search_business, business_contacts), `create_grid_cells_table`, `create_suppression_entries_table`; models; `app/Http/Controllers/Api/V1/{LeadController,ExportController,SuppressionController,GeocodeController}.php`; resources; requests; `app/Actions/CreateSearch.php` (add `leads` type); tests `tests/Feature/{LeadSearchTest,LeadApiTest,ExportTest,SuppressionTest}.php`.

**Interfaces:**
- `businesses`: `id, workspace_id, stable_id (b_ + 14 hex), name, name_norm, primary_category, categories jsonb, address, lat, lng, geog geography(Point,4326), phone_e164, website, domain, email (best), rating numeric(2,1), review_count, google_data_id, google_place_id, osm_id, status (new|contacted|replied|won|lost|suppressed), score smallint, score_breakdown jsonb, enrich_status (pending|done|skipped|failed), enrich_note, provenance jsonb, first_seen_at, last_seen_at, timestamps`; unique (workspace_id, stable_id); partial uniques per workspace on google_data_id, osm_id; indexes on (workspace_id, domain), (workspace_id, phone_e164), GIST(geog), GIN(name_norm trgm).
- `search_business (search_id, business_id, primary key both)`; `business_contacts (id, business_id, kind email|phone|whatsapp|social, value, label, source, source_url, checked_at)` unique (business_id, kind, value); `source_records (id, source, source_id, payload jsonb, parser_version, fetched_at)` unique (source, source_id); `grid_cells (id, search_id, query, lat, lng, zoom, size_m, depth, status queued|done|split|blocked, result_count)`; `suppression_entries (id, workspace_id, kind domain|email|phone, value_hash, reason, user_id, created_at)` unique (workspace_id, kind, value_hash) — sha256 of normalised value.
- `POST /api/v1/searches` accepts `type: "leads"` with `params: {keywords: string[1..5], preset?: string, lat: -90..90, lng: -180..180, radius_km: 0.5..25, country: ISO-2, sources: ["maps","osm"] (min 1)}`; first job `search.orchestrate`.
- `GET /api/v1/searches/{id}/leads` (`leads.view`; filters `has_email, has_phone, has_website, has_whatsapp, min_rating, q`; sort `score|-score|name|rating|review_count`; 50 per page; suppressed hidden unless `include_suppressed=1`); `GET /api/v1/leads/{id}` (with contacts + sources + provenance); `PATCH /api/v1/leads/{id}` (`leads.edit`: status); `DELETE /api/v1/leads/{id}` (`leads.delete`: deletes and suppresses domain/email/phone); `POST /api/v1/leads/{id}/suppress` (`compliance.manage`); `GET /api/v1/searches/{id}/export?format=csv|xlsx` (`exports.run`, streamed, applies the same filters, excludes suppressed); `GET /api/v1/geocode?q=` (`searches.run`; proxies Nominatim, cached 24 h).
- Search progress payload extended: `progress = {done, total, message, stage: "discovering"|"enriching"|"done", found, merged, enriched}`.

- [ ] Tests first for each endpoint (validation, permission 403, tenant 404, filters, sort, export excludes suppressed, delete suppresses) → red → implement → green.

### Task 6: Worker orchestration, resolver, scoring

**Files:** Create `workers/leadforge/jobs/{orchestrate,maps_cell,osm_area,enrich_site}.py`, `workers/leadforge/resolve/{__init__,normalize,merge}.py`, `workers/leadforge/scoring/score.py`, `workers/leadforge/runner/searches.py`; tests `workers/tests/{test_resolve,test_score,test_orchestration}.py`.

**Interfaces:**
- `normalize.phone_e164(raw, region) -> str|None`, `normalize.domain(url) -> str|None` (eTLD+1; ignores facebook/instagram/linktr.ee/wa.me/google hosts), `normalize.name_norm(name) -> str`.
- `merge.upsert_business(conn, workspace_id, search_id, rec: SourceRecord, region) -> (business_id, created: bool)` — cascade google_data_id → osm_id → domain → phone; survivorship: rating/review_count from Maps, phone prefers Maps then OSM, website/email first non-empty, categories union; writes provenance, links `search_business`, stores `source_records` (upsert) and `business_contacts` for phone/email/website-from-source.
- `score.score(business_row, contacts, keywords) -> (int, dict)` per the v0 ruling.
- `searches.maybe_finish(conn, search_id)` — if no queued/running jobs for the search, set status done + stage done.
- Handlers: `search.orchestrate` (plan cells for each keyword → insert `grid_cells` + `maps.cell` jobs; insert `osm.area` job; set progress total); `maps.cell` (engine search; upsert records inside circle; if capped → split children jobs; on blocked → mark cell blocked, no retry); `osm.area`; `enrich.site` (crawl; store contacts; set enrich_status; rescore). Each handler ends with `maybe_finish`. A single `MapsEngine` is reused per worker process.

- [ ] Tests first (`test_maps_and_osm_merge_on_phone`, `test_domain_match_merges`, `test_survivorship_prefers_maps_rating`, `test_provenance_recorded`, `test_score_v0_breakdown`, `test_orchestrate_creates_cells_and_osm_job`, `test_maybe_finish_only_when_no_pending`) → red → implement → green.

### Task 7: UI — wizard, leads table, lead drawer

**Files:** Create `resources/js/views/NewSearchView.vue`, `resources/js/components/{AreaPicker,LeadsTable,LeadDrawer,SourceBadge,StageProgress}.vue`; modify `SearchesView.vue` (primary action "New search"; demo moves to a secondary menu), `SearchDetailView.vue` (stage progress + leads for `leads` searches), `router.js`, `AppLayout.vue` (mobile bottom nav).

**Interfaces:** consumes Task 5 API. Leaflet + OSM tiles (attribution shown). Leads table: PrimeVue DataTable (lazy) desktop / card list mobile; filters chips; export menu (CSV/XLSX); row → drawer with fields + source badges + dates, contacts with copy buttons, website/maps links, status select, suppress/delete with confirm.

- [ ] Build; drive live: create "dentist" search around a small radius, watch stages, open a lead, export CSV, suppress one, confirm hidden; check desktop + 375 px, dark + light; console clean.

### Task 8: Gate run, review, push

- [ ] Live gate: one niche × one city (e.g. "dentist", Karachi centre, radius 8 km): ≥ 500 deduped leads or a documented reason (cap/blocks), duplicate rate < 3 % (sample 100), 50-lead manual field check, site email found on ≥ 30 % of sites with websites, zero unhandled blocks.
- [ ] Independent code review of the Phase 1 diff; fix findings; full test suites; CI green; push.
