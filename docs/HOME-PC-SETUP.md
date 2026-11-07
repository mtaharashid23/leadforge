# Moving LeadForge to the home PC

Everything in git comes with `git clone`. This page lists what git does **not** carry, how to set the
project up on the new machine, and how to bring the existing data along. Status and open items: [STATUS.md](STATUS.md).

## 1. What to take from the work PC (not in git)

| # | Item | Where on the work PC | Size | Needed? |
|---|---|---|---|---|
| 1 | `.env` (all keys and secrets) | `C:\laragon\www\lead-finder-tool\.env` | tiny | **Yes.** Keep `APP_KEY` the same: integration secrets (Sheets URL, HubSpot/Pipedrive tokens…) are encrypted with it. Carry it on a USB stick or a password manager, never by chat or email. |
| 1b | `.env.testing` (points tests at `leadforge_test` only) | project root | tiny | **Yes** (or recreate it, step 3) |
| 2 | Database backup | `C:\laragon\www\lead-finder-tool\_home-pc-transfer\leadforge-dev.dump` | ~2.4 MB | **Yes**, to keep searches, leads, labels, profiles, pipeline, integrations and users. Without it you start empty (seed accounts only). Make a fresh one just before you leave (command below). |
| 3 | Foursquare extracts | `workers\data\fsq\*.parquet` (11 countries) | ~1.6 GB | Optional. Saves the re-download; without it the first search per country downloads its extract again (needs `HF_TOKEN`). |
| 4 | OpenStreetMap extracts | `workers\data\osm\` (Pakistan + GCC `.pbf` + `regions.json`) | ~400 MB | Optional. Saves the download; the Overpass database itself is rebuilt from these (step 6). |
| 5 | Common Crawl index map | `workers\data\cc\*.ranges.json` | <1 MB | Optional (rebuilt in ~30 s on first use). |
| 6 | Agent notes | `docs/agent-notes/` (in git) | — | Comes with git. Claude Code on the home PC should read `CLAUDE.md`, `docs/STATUS.md` and `docs/agent-notes/`. |

Fresh database backup on the work PC (read-only, safe):

```bash
docker compose exec -T db pg_dump -U leadforge -d leadforge -Fc > _home-pc-transfer/leadforge-dev.dump
```

Not worth copying: Docker volumes (`leadforge_pgdata`, `leadforge_overpass_db` ~6.5 GB), `vendor/`, `node_modules/`, `public/build/` — all rebuilt.

## 2. Install on the home PC

1. Git, Docker Desktop (WSL2), Node 20+, and Laragon with PHP 8.3 (`pdo_pgsql` on). Note the PHP path (on the work PC it is `C:\laragon\bin\php\php-8.3.30-Win32-vs16-x64\php.exe`; update `CLAUDE.md` if it differs).
2. Clone into Laragon's www folder so the site becomes `lead-finder-tool.test`:
   ```bash
   cd C:\laragon\www
   git clone https://github.com/mtaharashid23/leadforge.git lead-finder-tool
   cd lead-finder-tool
   ```
3. Put the carried `.env` and `.env.testing` in the project root. Check `APP_URL=https://lead-finder-tool.test`. If `.env.testing` was not carried, create it (it is git-ignored) with `APP_ENV=testing`, an `APP_KEY`, the `DB_*` values from `.env` but `DB_DATABASE=leadforge_test`, and `CACHE_STORE=array`, `SESSION_DRIVER=array`, `QUEUE_CONNECTION=sync`, so tests never touch the dev database.
4. Copy the carried `workers\data\` folders (optional items 3–5) into `workers\data\`.
5. Start the database and Redis, install and build:
   ```bash
   docker compose up -d db redis
   composer install
   npm install && npm run build
   ```
6. **Database: either restore the backup or start empty.**
   - Restore (keeps everything):
     ```bash
     docker compose cp _home-pc-transfer/leadforge-dev.dump db:/tmp/leadforge.dump
     docker compose exec -T db pg_restore -U leadforge -d leadforge --no-owner --clean --if-exists /tmp/leadforge.dump
     php artisan migrate --force
     php artisan migrate --env=testing --force
     ```
     (`--clean` replaces what is in `leadforge`, which on a new PC is empty. Never point it at a database you want to keep.)
   - Or empty: `php artisan migrate --seed` then `php artisan migrate --env=testing`.
7. Worker and own OpenStreetMap server:
   ```bash
   docker compose --profile worker up -d --build worker
   docker compose --profile osm up -d overpass
   php artisan leadforge:osm-regions rebuild
   ```
   The Overpass rebuild imports the `.pbf` files and takes a while (tens of minutes). Without it, searches use the public mirrors.
8. Laragon: Menu → Apache → SSL on, reload. Open `https://lead-finder-tool.test` and sign in.
9. Check:
   ```bash
   php artisan test
   docker compose --profile worker run --rm -T -e DATABASE_URL=postgresql://leadforge:leadforge_dev@db:5432/leadforge_test worker pytest -q
   ```
   Then run one small live search (new niche + city) and watch it finish.

## 3. Local AI on the home PC (planned)

The home PC is where the local model runs (the work PC uses Gemini + Groq):

1. Install Ollama for Windows, then `ollama pull qwen3:4b` (~2.5 GB).
2. In `.env`: `LLM_MODE=local` and `LOCAL_LLM_URL=http://host.docker.internal:11434/v1` (model default `qwen3:4b`).
3. `docker compose --profile worker up -d --force-recreate worker`.
4. Test: keyword suggestions on a niche profile, an AI opener in a lead drawer, AI fit on a new search.
The gateway uses either cloud (Gemini/Groq) or local, not both.

## 4. Things that differ per machine

- **Google Maps runs from the machine's own internet connection.** A new home IP starts with a clean slate; keep searches polite (the engine backs off on any block and never evades).
- **MCP tokens** are stored in the database: they come along with the backup. Claude Desktop on the home PC needs its own token (Integrations → AI assistants) and the endpoint `https://lead-finder-tool.test/mcp`.
- **Apps Script (Google Sheets)** keeps working (it is on Google's side); only the `SHARED_KEY` rotation in STATUS.md is pending.
