<div align="center">

<img src="public/icons/pwa-192x192.png" width="88" alt="LeadForge" />

# LeadForge

**Every business, one record.**

A self-hosted lead engine. Pick a niche and a city — LeadForge searches public sources,<br />
merges duplicates into one record per business, checks the contacts and ranks who to call first.

<br />

![Laravel](https://img.shields.io/badge/Laravel-13-ff2d20?style=flat-square&logo=laravel&logoColor=white)
![Vue](https://img.shields.io/badge/Vue-3-42b883?style=flat-square&logo=vuedotjs&logoColor=white)
![PrimeVue](https://img.shields.io/badge/PrimeVue-5-41b883?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.12-3776ab?style=flat-square&logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17%20%2B%20PostGIS-336791?style=flat-square&logo=postgresql&logoColor=white)
![PWA](https://img.shields.io/badge/PWA-installable-d9622c?style=flat-square&logo=pwa&logoColor=white)
![Status](https://img.shields.io/badge/status-Phase%204%20complete-17171b?style=flat-square)

<br />

<img src="docs/screenshots/overview-dark.jpg" alt="LeadForge workspace overview" width="100%" />

</div>

<br />

## Why LeadForge

Lead tools rent you someone else's database, charge per contact, and still miss half the businesses in a city. LeadForge takes the opposite approach:

- **Own the engine.** Every core piece — the Maps engine, crawler, contact extractor, email verifier, deduper, scorer and search index — is built in this repo. Paid services are optional plug-ins behind feature flags, never requirements.
- **Measure coverage, don't guess it.** Each search reports how many businesses every source found and how much they overlap, so "nothing missed" is a number, not a promise.
- **One business, one record.** Results from every source merge into a single entity with field-level provenance: every value keeps its source and the date it was checked.
- **Public business data only.** No personal profiles, no logged-in scraping, no CAPTCHA solving or fingerprint spoofing. When a site pushes back, LeadForge backs off.

## Screenshots

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/login-dark.jpg" alt="Sign in" /></td>
    <td width="50%"><img src="docs/screenshots/run-live-dark.jpg" alt="Live job progress" /></td>
  </tr>
  <tr>
    <td align="center"><sub><b>Sign in</b> — split brand panel, double-bezel form</sub></td>
    <td align="center"><sub><b>Live run</b> — progress streamed from the Python worker over SSE</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screenshots/new-run-dark.jpg" alt="New run slide-over" /></td>
    <td width="50%"><img src="docs/screenshots/overview-light.jpg" alt="Light theme" /></td>
  </tr>
  <tr>
    <td align="center"><sub><b>New run</b> — slide-over panel with estimate</sub></td>
    <td align="center"><sub><b>Light theme</b> — same tokens, AA contrast</sub></td>
  </tr>
</table>

<div align="center">
  <img src="docs/screenshots/mobile-dark.jpg" alt="Mobile" width="260" />
  <br />
  <sub><b>Mobile / installed PWA</b> — card layout, no sideways scrolling</sub>
</div>

## What it does

| Capability | Status |
|---|---|
| Workspaces, roles (owner · admin · member · viewer), permission-gated API | **Shipped** |
| Postgres job queue with leases, fencing tokens, retries and dead-lettering | **Shipped** |
| Python worker runtime with live progress to the dashboard (SSE) | **Shipped** |
| "Forge" dashboard — dark/light, mobile-first, accessible | **Shipped** |
| Installable PWA with offline page and update prompt | **Shipped** |
| Own Google Maps engine: real browser, adaptive quadtree grid, polite pacing, block back-off (never evasion) | **Shipped** |
| OpenStreetMap connector (Overpass, niche tag presets) | **Shipped** |
| Website crawler: emails (incl. obfuscated / Cloudflare-protected), phones, WhatsApp links, socials, JSON-LD; robots.txt + SSRF guard | **Shipped** |
| Exact-key dedupe (Google id → OSM id → domain → E.164 phone) with field-level provenance | **Shipped** |
| Search wizard (map area picker), live stage progress, leads table + drawer, CSV/XLSX export, do-not-contact list | **Shipped** |
| Own email verifier (DNS mode by default, SMTP probe behind a flag), phone verification, role-email discovery | **Shipped** |
| Tech-stack detection and website audit (HTTPS/SSL, mobile, speed, staleness, analytics) | **Shipped** |
| Score v1: fit · need · timing · reach · size, renormalised, with tier and confidence | **Shipped** |
| Fuzzy dedupe (name + PostGIS distance) with auto-merge, review queue and exact undo | **Shipped** |
| Coverage per grid cell (capture–recapture band) on a leads map | **Shipped** |
| Own Overpass server for OpenStreetMap (cache, cooldowns, public mirrors as fallback) | **Shipped** |
| Foursquare OS Places connector (local country extract, needs a free Hugging Face token) | **Shipped** |
| Google Maps Full mode per lead (opening hours, missing phone/website) | **Shipped** |
| Niche profiles (offer, synonyms, exclusions, need signals) with multilingual suggestions | **Shipped** |
| Free AI gateway (Groq / Gemini / local), off by default, rule fallbacks everywhere | **Shipped** |
| Feedback learning: keep / maybe / reject → score adjusts (±10), suggested exclusions | **Shipped** |
| Pipeline board, saved searches on a schedule with new-only, notifications | **Shipped** |
| Openers (template, or AI), coverage boost for weak cells | **Shipped** |
| Exports: CSV/XLSX, signed webhook, Google Sheets (Apps Script), HubSpot, Pipedrive, Instantly | **Shipped** |
| Buying signals with dated evidence links: hiring (job posts, public ATS boards, careers pages), newly listed (Foursquare / OSM), new website (RDAP), reviews on the business's own site; they fill the score's Timing with age decay | **Shipped** |
| Website watch for pipeline leads (weekly re-crawl, "what changed" in the bell) | **Shipped** |
| Common Crawl discovery: business websites on country domains (.pk, .ae, .co.uk…) the map sources miss, verified by our own crawl; Shopify-store filter | **Shipped** |
| Companies House (UK, your free key): legal name, status, industry codes, new and dissolved companies | **Shipped** |
| Site ownership guard: lapsed business domains now run by someone else are ignored and their old contacts removed | **Shipped** |
| MCP server: ask Claude Desktop / Claude Code about your leads (per-workspace tokens, read or read + start searches) | **Shipped** |
| Meta Ad Library / Instagram signals | Not built (needs your own Meta app) |

## Architecture

```mermaid
flowchart LR
    UI["Vue 3 + PrimeVue SPA<br/>(installable PWA)"] -->|"Sanctum cookie auth"| API["Laravel 13 API<br/>auth · RBAC · tenancy"]
    API -->|"one transaction:<br/>searches + worker_jobs"| PG[("PostgreSQL 17<br/>PostGIS · pg_trgm")]
    PG -->|"FOR UPDATE SKIP LOCKED<br/>+ lease"| W["Python workers<br/>connectors · enrichment"]
    W -->|"fenced progress writes"| PG
    API -->|"SSE stream<br/>(persisted snapshot)"| UI
    W --- R[("Redis 7<br/>rate limits · caches")]
```

- **Laravel owns the schema.** All DDL lives in Laravel migrations; the Python workers read and write the tables but never migrate them. Job types and statuses are pinned in [`contracts/job-types.json`](contracts/job-types.json).
- **Postgres is the queue.** Workers claim jobs with `FOR UPDATE SKIP LOCKED` and a lease. Every write after a claim is fenced on `(locked_by, attempts)`, so a worker that stalled and lost its lease can never complete, fail or report progress for a job someone else now owns. Jobs that keep crashing are reaped to `dead` after `max_attempts`.
- **Progress survives refreshes.** Workers persist a progress snapshot on the search row; the SSE endpoint streams changes from that snapshot, so a reconnect always resumes at the latest state.
- **Tenancy from day one.** Every tenant-owned row carries `workspace_id`, stamped server-side and never mass-assignable; cross-workspace reads return 404.

The full design — sources, Maps engine, enrichment DAG, verifier, dedupe, scoring, data model, API, compliance and roadmap — is in [`docs/LEADFORGE-ARCHITECTURE.md`](docs/LEADFORGE-ARCHITECTURE.md), backed by the research notes in [`docs/research/`](docs/research/).

## Tech stack

| Layer | Choice |
|---|---|
| App & API | Laravel 13 · PHP 8.3 · Sanctum SPA auth |
| Frontend | Vue 3 · Vite 8 · PrimeVue 5 (styled, custom "Forge" preset) · Tailwind CSS 4 · Pinia · Phosphor icons · Geist & Geist Mono |
| PWA | vite-plugin-pwa (injectManifest) · Workbox — app shell precached, `/api` never cached |
| Workers | Python 3.12 · psycopg 3 · Playwright · httpx · dnspython · email-validator · DuckDB |
| Data | PostgreSQL 17 · PostGIS 3.5 · pg_trgm · Redis 7 |
| Infra | Docker Compose · GitHub Actions CI |

## Getting started

**Prerequisites:** PHP 8.3 with `pdo_pgsql`, Composer, Node 20+, Docker Desktop. On Windows, [Laragon](https://laragon.org) serves the app.

```bash
git clone https://github.com/mtaharashid23/leadforge.git
cd leadforge
docker compose up -d db redis
```

```bash
composer install
cp .env.example .env
php artisan key:generate
php artisan migrate --seed
npm install && npm run build
```

```bash
docker compose --profile worker up -d worker
```

Open the app through Laragon at `https://lead-finder-tool.test` (enable *Menu → Apache → SSL*). Use HTTPS: browsers only run service workers on secure origins, and Windows' built-in PHP server is single-process, so it would block the live-progress stream.

| Dev account | Password | Role |
|---|---|---|
| `admin@leadforge.test` | `password` | owner |
| `viewer@leadforge.test` | `password` | viewer |

Seeded for local development only; override with `SEED_ADMIN_PASSWORD`. The seeder refuses to run in production.

<details>
<summary><b>Environment variables</b></summary>

| Variable | Purpose |
|---|---|
| `DB_*` | Postgres (Docker publishes it on `127.0.0.1:5433`) |
| `APP_URL` | Must match the URL you browse; Sanctum derives its stateful domain from it |
| `VITE_PRIMEUI_LICENSE` | PrimeVue 5 license key (bundled into the frontend build; keep `.env` out of git) |
| `SEED_ADMIN_PASSWORD` | Password for the seeded dev accounts |

Worker (Docker): `DATABASE_URL`, `LEASE_SECONDS` (default 180), `WORKER_ID` (defaults to hostname + PID), `VERIFIER_MODE` (`dns` default; `smtp` probes mail servers, needs outbound port 25 plus `SMTP_HELO` / `SMTP_MAIL_FROM`), `DNS_SERVERS` (resolvers the email verifier queries; default `1.1.1.1,8.8.8.8,9.9.9.9`, or `system`).

Own OpenStreetMap server (free, replaces the overloaded public Overpass). Pick the regions you work in, by Geofabrik id, and the command downloads them and rebuilds the server (several regions are merged into one database):

```bash
php artisan leadforge:osm-regions add asia/gcc-states
php artisan leadforge:osm-regions            # list
php artisan leadforge:osm-regions rebuild    # monthly refresh
```

Workers ask it only for searches inside a loaded region (Geofabrik border files) and use the public mirrors elsewhere.

Foursquare OS Places (optional, free): accept the dataset terms on Hugging Face, create a read token and put `HF_TOKEN=...` in `.env`. The first search in a country downloads that country's extract automatically (a few minutes, once; refreshed after 45 days) into `workers/data/fsq/` (git-ignored); every search after that runs offline.

Free AI (optional; everything works without it): put `LLM_MODE=api` plus a free `GROQ_API_KEY` (console.groq.com) and/or `GEMINI_API_KEY` (aistudio.google.com) in `.env`, or `LLM_MODE=local` with `LOCAL_LLM_URL=http://host.docker.internal:11434/v1` for Ollama. Then restart the worker. AI adds keyword suggestions, a fit check for leads the rules are unsure about, and AI-written openers; emails and phone numbers are removed before any text leaves your machine.

Companies House (optional, UK only): a free key from developer.company-information.service.gov.uk (application type "Live", key type "REST") in `.env` as `COMPANIES_HOUSE_API_KEY=...`, then restart the worker. UK leads get their registered company; off when empty.

AI assistants (MCP): Integrations → AI assistants → Create token. The token is shown once with ready-to-paste setup for Claude Code (`claude mcp add --transport http …`) and Claude Desktop (`mcp-remote`). Endpoint: `https://lead-finder-tool.test/mcp`. A token sees only the workspace it was made in and works on `/mcp` only.

Test database: `php artisan migrate --env=testing` (`.env.testing` points only at `leadforge_test`). Never run `migrate:fresh` without checking which database it targets.
</details>

<details>
<summary><b>PWA notes</b></summary>

- Manifest and icons: `public/build/manifest.webmanifest`, `public/icons/` (regenerate from `public/icons/icon-source.svg` with `npx pwa-assets-generator`).
- Service worker source: [`resources/js/sw.js`](resources/js/sw.js). It precaches the built JS/CSS/fonts/icons, sends navigations to the network, and falls back to `public/offline.html` when offline.
- `/api/*` and `/sanctum/*` are network-only: leads are live, authenticated data.
- New versions wait for the user to click **Reload** in the update prompt.
</details>

## Tests

```bash
php artisan test
```

```bash
docker compose --profile worker run --rm -e DATABASE_URL=postgresql://leadforge:leadforge_dev@db:5432/leadforge_test worker pytest -q
```

Laravel: auth, RBAC, tenant isolation, job creation, SSE stream, status counts. Workers: concurrent claims, lease reclaim, backoff, dead-lettering, lease fencing, reaping, payload trust. CI runs both suites plus the frontend build on every push.

## Project structure

```
app/                 Laravel: actions, controllers, models, permissions
resources/js/        Vue SPA: views, components, composables, theme, service worker
database/            migrations (single owner of the schema), seeders
app/Mcp/             MCP server and its tools (AI assistants)
workers/leadforge/   Python: job runner, queue, connectors (maps, osm, fsq, cc, registry), enrichment, signals, scoring
contracts/           Laravel ↔ worker contract (job types, statuses)
docs/                architecture spec, STATUS (open items), HOME-PC-SETUP, agent notes, research, phase plans, screenshots
docker/              Postgres init (PostGIS, pg_trgm, test DB)
```

## Roadmap

| Phase | Scope | Gate |
|---|---|---|
| **0 — Foundations** ✓ | Auth, RBAC, tenancy, Postgres queue, Python runner, live progress, Forge UI, PWA, CI | UI job → worker → live progress → done |
| **1 — Maps + OSM + crawl** ✓ | Own Maps engine, OSM connector, site crawler, exact dedupe, leads table, CSV export, suppression | ≥ 500 deduped leads for one niche × city, ≥ 95% field accuracy |
| **2 — Contactable + coverage** ✓ | Email verifier, discovery, tech detect, audit, FSQ, own Overpass, fuzzy dedupe, coverage map, Maps Full mode | Verifier ≥ 95% on golden corpus, dedupe precision ≥ 98% |
| **3 — Intelligence** ✓ | Niche profiles, AI expansion, scoring + feedback, pipeline, schedules, exports | Top-tier keep rate ≥ 60% (passed at 95% confidence) |
| **4 — Signals** ✓ | Hiring, new listings, new websites, reviews, website watch, Common Crawl, Companies House, MCP server (Meta skipped) | Per-signal yield and precision report (spec §35) |

Where things stand and every open item: [`docs/STATUS.md`](docs/STATUS.md). Moving to another PC: [`docs/HOME-PC-SETUP.md`](docs/HOME-PC-SETUP.md).

## Responsible use

LeadForge collects **public business information only**. It honours `robots.txt`, rate-limits per host, never bypasses anti-bot measures, keeps the source and date of every field, and ships a suppression list and one-click delete from Phase 1. Outreach laws differ by country (CAN-SPAM, GDPR/PECR, CASL, Spam Act); the compliance model and its limits are described in the [architecture spec](docs/LEADFORGE-ARCHITECTURE.md#15-compliance--safety-phase-1-se). It is not legal advice.

## License

Proprietary — all rights reserved. Not for redistribution.
