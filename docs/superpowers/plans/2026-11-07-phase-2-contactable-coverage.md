# Phase 2 — Contactable + Coverage Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (skills/subagent-driven-development/subagent-driven-development.md) or superpowers:executing-plans (skills/executing-plans/executing-plans.md). Steps use checkbox (`- [ ]`) syntax.

**Goal:** Every lead says how reachable it really is (verified email / phone verdicts), what its website lacks (tech + audit), duplicates the exact matcher missed are merged or queued for review, and every search shows how much of the area it probably covered, with more sources (self-hosted OSM, Foursquare OS Places) and full Maps details on demand.

**Architecture:** New worker stages hang off the existing DAG. `enrich.site` keeps crawling and now also records tech fingerprints and a site audit, then enqueues `enrich.verify`, which verifies every email contact (DNS mode by default, SMTP behind a flag) and the phone, then rescores with score v1. When a search's discovery and enrichment jobs are settled, the last finisher enqueues `resolve.fuzzy` (auto-merge ≥ 0.85, review queue 0.65–0.85) and then `coverage.compute`. The search is done only after those. Manual merge/undo from the UI also runs as worker jobs (`resolve.merge`, `resolve.unmerge`), so there is one merge implementation (Python). New sources: `osm.area` points at our own Overpass first; `fsq.area` queries a local Foursquare OS Places extract with DuckDB; `maps.place` fetches Full-mode details for leads the user selects.

**Tech Stack:** Phase 1 stack + `dnspython` (ISC), `email-validator` (Unlicense), `duckdb` (MIT); Overpass API in its own container (AGPL service, not linked into our code); Geofabrik extracts (ODbL); FSQ OS Places (Apache-2.0, gated on Hugging Face).

**Spec:** [LEADFORGE-ARCHITECTURE.md](../../LEADFORGE-ARCHITECTURE.md) §4.2–4.3, §5.1 (Full mode), §7 stages 5–8, §8, §9 step 4, §10, §19 Phase 2, §23.1–23.4, §23.8–23.9, §25 (zero-cost flags), §28, §29.1 backlog 1–5, §31.

## Global Constraints

- Everything from the Phase 0 and 1 plans still holds (migrations own DDL, server-stamped `workspace_id`, `can:` gate per route, no GPL/AGPL code in our code, never evade blocks, provenance on every field, §28 UI bar).
- Zero cost by default. Paid or account-bound pieces sit behind flags: `VERIFIER_MODE=dns|smtp` (default `dns`), `FSQ_ENABLED` (needs the user's free Hugging Face token), `SEARCH_PROVIDER=none|brave`, `COMPANIES_HOUSE_KEY`.
- SMTP probing: never `DATA`, never send mail, per-MX rate limit, stop on any block reply. Default off because home ISPs block port 25.
- `unknown` is never turned into `invalid`. In DNS mode no email is ever called `valid`; the best DNS verdict is `likely_valid`.
- Guessed emails: role mailboxes only (`info@`, `contact@`), marked `origin=guessed`; no personal-name patterns in Phase 2 (needs SMTP and a jurisdiction gate, §23.8).
- Fuzzy merge never auto-merges two records that carry different ids from the same source (two Google listings) — those go to the review queue. Every merge writes a full snapshot to `merge_log` so it can be undone.
- Coverage is an indicator with a band, never a precise "% found" claim (§23.2).
- Big downloads (Overpass image + Pakistan extract, FSQ extract) only after the user says yes.

## Rulings (my calls)

- Verdict set: `valid`, `valid_soft`, `likely_valid`, `risky`, `invalid`, `unknown`, each with a confidence 0–1 and the raw evidence (MX hosts, codes) in `verify_detail`.
- Phone verdict: `verified` = valid number and seen in ≥ 2 independent sources (Maps, OSM, FSQ, own site) or published as `wa.me` by the business; `plausible` = valid, one source; `invalid` = fails `is_valid_number`.
- Score v1 = §10 dimensions with §23.1 renormalisation: fit 25, need 25, timing 20 (not measured until Phase 3/4), reach 15, size 15; `score_confidence = Σ measured weights / 100`; tiers strong ≥ 80, promising ≥ 65, plausible ≥ 50, else low; tier is `provisional` when confidence < 0.6.
- Fuzzy score = 0.45·name trigram + 0.25·distance (1 at 0 m → 0 at 150 m) + 0.15·address trigram + 0.15·(same phone or domain); hard bonus to 0.95 when name ≥ 0.9 and distance ≤ 30 m.
- Coverage cells = the search's initial ~2 km Maps cells; per cell: count per source, pairwise overlaps, Chapman estimate `N = (n1+1)(n2+1)/(m+1) − 1` for the best-overlapping pair, band high ≥ 0.8, medium ≥ 0.5, else low; `insufficient` when the overlap m < 3.

## Review Focus

1. DNS-mode verifier: syntax-invalid, NXDOMAIN, null MX and private-IP MX → `invalid`; resolver timeout → `unknown`; never `valid` (Task 2 tests).
2. Fuzzy merge of two different Google ids lands in the review queue, not auto-merged (Task 5 `test_two_google_ids_never_auto_merge`).
3. Undo restores the merged business, its contacts, sources and search links exactly (Task 5 `test_unmerge_restores_snapshot`).
4. A search is marked done only after fuzzy + coverage jobs finish (Task 5/6 tests).
5. Score v1 renormalises when dimensions are unknown and labels the tier provisional (Task 4 tests).

---

### Task 1: Contracts, deps, schema

**Files:** `workers/pyproject.toml` (+ `dnspython`, `email-validator`), `contracts/job-types.json`, migration `2026_11_07_000001_phase2_contactable.php`.

- `business_contacts` + `verdict`, `confidence`, `verify_detail jsonb`, `verified_at`, `origin` (`published|guessed`).
- `businesses` + `tech jsonb`, `site_audit jsonb`, `phone_verdict`, `email_verdict` (best of its emails), `score_confidence`, `tier`, `fsq_id` (+ partial unique per workspace).
- `domain_email_profiles` (shared DNS cache): `domain` unique, `mx jsonb`, `has_mx`, `null_mx`, `provider`, `catch_all`, `status`, `checked_at`.
- Job types: `enrich.verify {search_id, business_id}`, `resolve.fuzzy {search_id}`, `resolve.merge {search_id, candidate_id}`, `resolve.unmerge {search_id, merge_log_id}`, `coverage.compute {search_id}`, `fsq.area {search_id}`, `maps.place {search_id, business_id}`.

- [x] Migration up/down clean on `leadforge_test`; worker image builds; both suites green. (Only `enrich.verify` added to the contract so far; other job types land with their tasks. `business_contacts.seen_in` added so corroboration across sources is kept.)

### Task 2: Email + phone verifier (DNS mode, SMTP behind flag)

**Files:** `workers/leadforge/verify/{__init__,syntax,lists,dns,smtp,verdict,phone}.py`, `jobs/enrich_verify.py`, tests in `workers/tests/verify/`, golden corpus `workers/tests/fixtures/verify/golden.json`, live gate script `workers/scripts/verify_gate.py`.

- `syntax.check(email) -> (normalized|None, reason)` via `email-validator` (no deliverability lookup).
- `lists`: role local parts, free providers (gmail, yahoo, outlook/hotmail/live, icloud, proton, yandex, aol, gmx, zoho mail), small disposable list in-repo.
- `dns.profile(domain, resolver) -> DomainProfile` (MX sorted by preference, null MX RFC 7505, A/AAAA fallback, MX hosts resolving only to private IPs, provider from MX host suffix), cached in `domain_email_profiles` 7 days, failures not cached.
- `smtp.probe(...)` (EHLO/MAIL FROM/RCPT/QUIT, catch-all random RCPT, greylist → unknown) — only when `VERIFIER_MODE=smtp`.
- `verdict.decide(syntax, profile, smtp, origin, on_own_domain) -> Verdict`.
- `phone.verdict(phone, sources, whatsapp_published) -> str`.
- `enrich.verify` job: verify each email contact, set phone verdict, best email verdict, rescore.

- [x] Tests first (fake resolver), red → green. Golden corpus (`tests/fixtures/verify/golden.json`, 43 cases, DNS-level ground truth) run live with `scripts/verify_gate.py`: **43/43 = 100 %** (first run 41/43: Docker's embedded DNS timed out on NXDOMAIN, fixed by querying `DNS_SERVERS` directly). Phone verdict lives in `searches.rescore`, so a second source upgrades it on merge.

### Task 3: Tech detect + site audit + role-email discovery

**Files:** `workers/leadforge/enrich/{tech,audit}.py`, changes to `crawl.py` (keep headers, timing, bytes) and `jobs/enrich_site.py`, tests + HTML fixtures.

- `tech.detect(html, headers, cookies) -> list[{name, category, evidence}]` — WordPress, Shopify, Wix, Squarespace, Webflow, Joomla, Drupal, GoDaddy builder, GA4/UA, GTM, Meta Pixel, Hotjar, Calendly/Setmore/Booksy/Fresha booking, WhatsApp widget, live chat (Tawk, Intercom, Crisp).
- `audit.audit(...) -> {https, ssl_days_left, viewport, page_kb, ttfb_ms, copyright_year, title, meta_description, issues: [...]}`; TLS expiry via a direct TLS handshake to the already-SSRF-checked public IP.
- Role-email discovery: no email found on site + domain has MX → `info@` and `contact@` as `origin=guessed` contacts (verdict decided in Task 2).

- [x] Tests first; crawl still respects robots/1 rps/SSRF; Phase 1 tests stay green. Guessed role emails are contacts only (never the lead's shown email, separate export column).

### Task 4: Score v1

**Files:** `workers/leadforge/scoring/score.py` (v1), tests; Laravel `LeadQuery` + resource expose `tier`, `score_confidence`, verdicts.

- [x] Tests first: renormalisation, provisional tier, reach from verdicts, need from audit issues and "no website". UI: verdict badges, tier, score dimensions with reasons, website health + tech in the drawer; filters Top leads / Deliverable email / Verified phone.

### Task 5: Fuzzy dedupe + review queue + undo

**Files:** migration (`merge_candidates`, `merge_log`), `workers/leadforge/resolve/fuzzy.py`, `jobs/resolve_fuzzy.py`, `jobs/resolve_merge.py`, `runner/searches.py` (finish pipeline), Laravel `MergeCandidateController` (`can:leads.view` list, `can:leads.edit` merge/reject/undo → queue jobs), Vue review-queue view, golden pairs `workers/tests/fixtures/dedupe/golden_pairs.json` from the Karachi gate data.

- [x] Tests first (10 fuzzy tests: auto-merge, two Google ids → review only, neighbours in one building, far branches, rejections respected, aliases, exact undo). `resolve.fuzzy` runs as a post-stage before the search is done. Review queue UI (Merge / Not the same / Undo) live-checked. Golden-pair numbers: `scripts/dedupe_gate.py`, recorded in spec §32.

### Task 6: Coverage per cell + leads map

**Files:** migration (`coverage_cells`), `workers/leadforge/coverage/estimate.py`, `jobs/coverage_compute.py`, API `GET searches/{id}/coverage` (`can:searches.view`), `LeadsMap.vue` (MapLibre, cells coloured by band, lead pins) on the search detail page.

- [x] Tests first (Chapman maths, bands, insufficient overlap, 3 sources, job). `LeadsMap.vue`: cells by band, pins by tier, popups, open lead from the map; English labels. Note: `overlaps` is a reserved word in Postgres, column is `pair_overlap`.

### Task 7: Self-hosted Overpass + Overpass hardening (needs user OK for download)

**Files:** `docker-compose.yml` (`overpass` service, profile `osm`), `connectors/osm/overpass.py` (own endpoint first, per-endpoint cooldown honouring `Retry-After` 30 s → 5 min, Postgres result cache 7 d with serve-stale on failure, bbox `nwr` queries snapped to a grid), README section.

- [x] Pakistan extract imported (Geofabrik, ~150 MB, data as of 2026-11-04); a 1.5 km query answers in ~0.3 s. Tests for own-first, cooldown, Retry-After, heartbeat, 7-day cache + 30-day stale fallback. Gotcha: the image creates `/db` as 0700, so the web process cannot reach the dispatcher socket; run `chmod 755 /db` once inside the container (README). Grid-snapped bbox queries skipped: our own server makes them unnecessary.

### Task 8: Foursquare OS Places connector (needs user's Hugging Face token)

**Files:** `connectors/fsq/{__init__,extract,query}.py`, `jobs/fsq_area.py`, resolver cascade adds `fsq_id`, `scripts/fsq_extract.py` (country extract → local parquet).

- [x] Tests on a tiny parquet fixture (name/category match, circle, closed places dropped, job, missing-extract note). Live extract done 2026-11-07 (PK, 60,510 open places, release 2026-10-15); phrase keywords also match on distinctive words.

### Task 9: Maps Full mode for selected leads

**Files:** `connectors/maps/place.py` (`/maps/preview/place` capture, parse review count, hours, extra categories), `jobs/maps_place.py`, API `POST leads/full-details` (`can:searches.run`, max 200 ids, creates a `full_details` search), UI action on the leads table.

- [x] Real `/maps/preview/place` capture as fixture; drawer button live-tested (hours filled). Review counts are NOT taken: Google shows logged-out visitors a limited view that hides them, and digging hidden values out would break the never-evade rule. Per-lead button in the drawer (bulk table action left for Phase 3 UX).

### Task 10: Optional connectors behind flags

**Moved to Phase 4 (decision 2026-11-07):** Brave needs a paid/credit-card key, Companies House needs a UK key and only helps UK searches, and Common Crawl discovery is a large build of its own (spec §4.2 already lists it under Phase 4). Empty interfaces would add code without value, so none were built. Nothing in the Phase 2 gate depends on them.

### Task 11: Gate run + docs

Karachi dentists again (Maps + own OSM + FSQ): verifier agreement, dedupe precision/recall on golden pairs, coverage report per cell; record as spec §32; commit + push.
