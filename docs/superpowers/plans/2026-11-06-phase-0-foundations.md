# Phase 0 — Foundations Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (skills/subagent-driven-development/subagent-driven-development.md) (recommended) or superpowers:executing-plans (skills/executing-plans/executing-plans.md) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A user logs in, creates a demo job from the Vue UI, a Python worker claims it from Postgres, and the UI shows live progress until done.

**Architecture:** Laravel 13 owns auth, tenancy, API and all DDL. It writes a `searches` row plus a `worker_jobs` row in one transaction. A Python asyncio-free runner claims `worker_jobs` with `FOR UPDATE SKIP LOCKED` and leases, runs a registered handler, and writes progress to `searches.progress`. The Vue 3 + PrimeVue SPA reads progress over SSE (server polls the DB row each second).

**Tech Stack:** PHP 8.3 (Laragon), Laravel 13.x + Sanctum, PostgreSQL 17 + PostGIS 3.5 (Docker), Redis 7 (Docker, unused until Phase 1), Python 3.12 + psycopg 3 (Docker), Vue 3 + Vite + PrimeVue 4 + Tailwind 4 + Pinia + vue-router.

**Spec:** [docs/LEADFORGE-ARCHITECTURE.md](../../LEADFORGE-ARCHITECTURE.md) — §3, §11, §12, §13, §14, §16, §19 Phase 0, §23.6.

## Global Constraints

- PHP 8.3 from `C:\laragon\bin\php\php-8.3.30-Win32-vs16-x64`; `pdo_pgsql` + `pgsql` enabled in its php.ini.
- Images: `postgis/postgis:17-3.5`, `redis:7-alpine`, `python:3.12-slim`. Host ports: Postgres **5433**, Redis **6380** (avoid Laragon's MySQL/Redis).
- Databases: `leadforge` (dev) and `leadforge_test` (tests); extensions `postgis`, `pg_trgm` in both.
- Every tenant-owned table has `workspace_id`, stamped server-side, never mass-assignable.
- Laravel migrations are the only DDL owner; Python never migrates.
- Queue table is named `worker_jobs` (Laravel's own `jobs` table stays for Laravel queues).
- Errors: Laravel native shapes; success responses are API Resources.
- Dev URL: `http://lead-finder-tool.test` (Laragon vhost, multi-process — needed for SSE). Tests never need it.
- No GPL/AGPL dependencies.

## Review Focus

1. Worker dies mid-job → lease expires → another worker reclaims it and the search still finishes (Task 4 test `test_expired_lease_is_reclaimed`).
2. Two workers polling at once never run the same job (Task 4 test `test_concurrent_claims_do_not_overlap`).
3. A user from workspace B requesting workspace A's search gets 404, not the data (Task 3 test `cross_workspace_search_is_not_found`).
4. SSE stream ends by itself within 30 s and sends `retry:`; reconnect gets the latest snapshot (Task 3 test `stream_sends_snapshot_and_retry`).
5. A handler that always throws ends `dead` after `max_attempts`, and the search shows `failed` with the error (Task 4 test `test_job_goes_dead_and_search_fails`).

---

### Task 1: Infra — git, Docker services, PHP pgsql

**Files:**
- Create: `.gitignore`, `docker-compose.yml`, `docker/postgres/init/01-init.sql`, `.env.docker.example`
- Modify: `C:\laragon\bin\php\php-8.3.30-Win32-vs16-x64\php.ini` (uncomment `extension=pdo_pgsql`, `extension=pgsql`; back up first)

**Interfaces:**
- Produces: Postgres at `127.0.0.1:5433` (db service name `db`, port 5432 inside the network), user `leadforge`, password `leadforge_dev`, DBs `leadforge` + `leadforge_test`; Redis at `127.0.0.1:6380`.

- [ ] Step 1: `git init`; `.gitignore` covers `vendor/ node_modules/ .env public/build/ public/hot storage/*.key __pycache__/ .venv/ .pytest_cache/`.
- [ ] Step 2: `docker-compose.yml` with services `db` (volume `pgdata`, healthcheck `pg_isready`), `redis`, and `worker` (built in Task 4; `profiles: ["worker"]` until then). `01-init.sql` creates `leadforge_test` and runs `CREATE EXTENSION IF NOT EXISTS postgis; CREATE EXTENSION IF NOT EXISTS pg_trgm;` in both DBs.
- [ ] Step 3: Enable pgsql extensions in php.ini.
- [ ] Step 4: Verify: `docker compose up -d db redis` then `docker compose exec db psql -U leadforge -d leadforge_test -c "select postgis_version(), extname from pg_extension"` lists postgis + pg_trgm; `php -m` lists `pdo_pgsql`.

### Task 2: Laravel 13 skeleton, tenancy, RBAC, auth

**Files:**
- Create (scaffold): Laravel 13 app at repo root (create-project into a temp dir, move files in; keep `docs/`).
- Create: migrations `create_workspaces_table`, `create_memberships_table`, `add_current_workspace_id_to_users_table`; `app/Models/Workspace.php`, `app/Models/Membership.php`; `app/Support/Permissions.php`; `app/Http/Controllers/Api/V1/AuthController.php`; `database/seeders/DevSeeder.php`
- Modify: `app/Models/User.php`, `app/Providers/AppServiceProvider.php`, `routes/api.php`, `phpunit.xml`, `.env.example`
- Test: `tests/Feature/AuthTest.php`, `tests/Feature/PermissionTest.php`

**Interfaces:**
- Produces: `Permissions::ROLES = ['owner','admin','member','viewer']`; `Permissions::MAP` (role → permission list) with permissions `searches.run`, `searches.view`, `leads.view`, `leads.edit`, `leads.delete`, `exports.run`, `profiles.manage`, `compliance.manage`, `settings.manage`. viewer = `searches.view, leads.view`; member = viewer + `searches.run, leads.edit, exports.run`; admin = all except `settings.manage`; owner = all.
- Produces: `User::currentWorkspaceId(): int`, `User::roleIn(int $workspaceId): ?string`, `User::hasPermission(string $perm): bool` (checks role in current workspace). Gates defined for every permission in `AppServiceProvider::boot()`.
- Produces: routes `POST /api/v1/auth/login` {email,password} → 200 `{data:{id,name,email,workspace_id,role,permissions[]}}` / 422; `POST /api/v1/auth/logout` → 204; `GET /api/v1/auth/me` → same shape / 401. Sanctum SPA cookie auth (`statefulApi()`), stateful domain `lead-finder-tool.test`.
- Seeder: workspace "Default", owner `admin@leadforge.test` / password from `SEED_ADMIN_PASSWORD` (default `password`, dev only), plus viewer `viewer@leadforge.test`.

- [ ] Step 1: Scaffold Laravel 13, `php artisan install:api` (Sanctum), set `.env` to pgsql 127.0.0.1:5433/leadforge; `phpunit.xml` → `DB_CONNECTION=pgsql`, `DB_DATABASE=leadforge_test`, port 5433.
- [ ] Step 2: Write failing tests: `login_returns_user_with_role_and_permissions`, `login_with_bad_password_is_422`, `me_requires_auth_401`, `viewer_lacks_searches_run` (`Gate::forUser($viewer)->denies('searches.run')`), `owner_has_all_permissions`.
- [ ] Step 3: Run `php artisan test` → FAIL.
- [ ] Step 4: Implement migrations, models, `Permissions`, gates, AuthController, seeder. `memberships` unique (user_id, workspace_id); role check constraint.
- [ ] Step 5: `php artisan test` → PASS. Commit.

### Task 3: Searches + worker_jobs contract, API, SSE

**Files:**
- Create: migrations `create_searches_table`, `create_worker_jobs_table`; `app/Models/Search.php`, `app/Models/WorkerJob.php`; `app/Actions/CreateSearch.php`; `app/Http/Controllers/Api/V1/SearchController.php`; `app/Http/Resources/SearchResource.php`; `app/Http/Requests/StoreSearchRequest.php`; `contracts/job-types.json`
- Modify: `routes/api.php`
- Test: `tests/Feature/SearchApiTest.php`

**Interfaces:**
- `searches`: `id, workspace_id, user_id, type text, params jsonb, status text CHECK in (queued,running,done,failed,cancelled) default queued, progress jsonb default '{"done":0,"total":0,"message":null}', error text null, started_at, finished_at, timestamps`. Index (workspace_id, id desc).
- `worker_jobs`: `id bigserial, workspace_id, search_id fk null, type text, payload jsonb, status text CHECK in (queued,running,done,failed,dead) default queued, priority smallint default 100, attempts int default 0, max_attempts int default 5, run_after timestamptz default now(), locked_by text null, locked_until timestamptz null, last_error text null, idempotency_key text unique null, timestamps`. Partial index `(priority, id) WHERE status='queued'` and index `(locked_until) WHERE status='running'`.
- `contracts/job-types.json`: `{"demo.count": {"payload": {"search_id": "int", "steps": "int 1..100", "step_seconds": "number 0..5"}}}`.
- `CreateSearch::handle(User $user, string $type, array $params): Search` — one DB transaction: insert search (workspace_id from user), insert worker_job `type='demo.count'`, payload `{search_id, steps, step_seconds}`.
- Routes (auth:sanctum): `GET /api/v1/searches` (`searches.view`, paginated 20, current workspace only); `POST /api/v1/searches` (`searches.run`; body `{type:"demo", params:{steps:1..100, step_seconds:0..5 default 1}}` → 201); `GET /api/v1/searches/{id}` (`searches.view`, 404 if other workspace); `GET /api/v1/searches/{id}/stream` → `text/event-stream`, emits `retry: 2000`, then `event: progress` with SearchResource JSON whenever `updated_at` changes, polling every 1 s, closes after 25 s or when status is terminal.

- [ ] Step 1: Failing tests: `create_search_inserts_search_and_worker_job_atomically` (both rows, payload values, workspace stamped even if request sends `workspace_id`), `steps_over_100_is_422`, `viewer_cannot_create_search_403`, `cross_workspace_search_is_not_found` (404), `index_lists_only_current_workspace`, `stream_sends_snapshot_and_retry` (search already `done` → response contains `retry: 2000` and `event: progress` and `"status":"done"`; terminal so it ends immediately).
- [ ] Step 2: Run → FAIL.
- [ ] Step 3: Implement. Stream uses `response()->stream()` with headers `Cache-Control: no-cache`, `X-Accel-Buffering: no`; releases the session lock before looping.
- [ ] Step 4: Run → PASS. Commit.

### Task 4: Python worker runner + demo handler

**Files:**
- Create: `workers/pyproject.toml`, `workers/Dockerfile`, `workers/leadforge/__init__.py`, `workers/leadforge/runner/{__init__,config,db,queue,registry,main}.py`, `workers/leadforge/jobs/{__init__,demo}.py`, `workers/tests/{conftest,test_queue,test_demo}.py`
- Modify: `docker-compose.yml` (enable `worker` service: build `./workers`, env `DATABASE_URL=postgresql://leadforge:leadforge_dev@db:5432/leadforge`, `WORKER_ID`, `LEASE_SECONDS=60`)

**Interfaces:**
- Consumes: `worker_jobs`, `searches` from Task 3 (tests require `php artisan migrate --env=testing` first).
- `queue.claim(conn, worker_id: str, limit: int = 1, lease_seconds: int = 60) -> list[Job]` — single UPDATE … WHERE id IN (SELECT … WHERE (status='queued' AND run_after<=now()) OR (status='running' AND locked_until<now()) ORDER BY priority, id FOR UPDATE SKIP LOCKED LIMIT n) RETURNING *; sets running, locked_by, locked_until, attempts+1.
- `queue.complete(conn, job_id: int) -> None`; `queue.fail(conn, job: Job, error: str) -> str` returns new status: `queued` with `run_after = now() + min(5 * 2**attempts, 600)s` if attempts < max_attempts, else `dead`.
- `queue.heartbeat(conn, job_id, lease_seconds)` extends `locked_until`.
- `registry.handler(type: str)` decorator; `registry.get(type) -> Callable[[Ctx, Job], None]`; unknown type → fail with `unknown job type`.
- `Ctx.progress(search_id, done, total, message)` updates `searches.progress`, sets `status='running'`, `started_at` if null, `updated_at=now()`; `Ctx.finish(search_id)` sets done + `finished_at`; on job `dead` the runner sets the search `failed` with `error`.
- `jobs/demo.py`: `@handler("demo.count")` loops `steps`, sleeps `step_seconds`, reports progress, heartbeats every step.
- `main.py`: loop `claim → run → complete/fail`, idle sleep 1 s, graceful SIGTERM/SIGINT.

- [ ] Step 1: Failing tests: `test_claim_marks_running_and_leases`, `test_concurrent_claims_do_not_overlap` (two connections, 10 jobs, union of claims = 10, intersection empty), `test_expired_lease_is_reclaimed`, `test_fail_schedules_retry_with_backoff`, `test_job_goes_dead_and_search_fails`, `test_demo_handler_reports_progress_to_done`, `test_unknown_type_fails`.
- [ ] Step 2: Run `docker compose run --rm worker pytest -q` (DATABASE_URL pointed at leadforge_test) → FAIL.
- [ ] Step 3: Implement.
- [ ] Step 4: Run → PASS. Commit.

### Task 5: Vue 3 + PrimeVue SPA shell

**Files:**
- Create: `resources/js/app.js` (replace), `resources/js/App.vue`, `resources/js/router.js`, `resources/js/stores/auth.js`, `resources/js/api/http.js`, `resources/js/composables/useLiveSearch.js`, `resources/js/views/{LoginView,SearchesView,SearchDetailView}.vue`, `resources/js/layouts/AppLayout.vue`, `resources/views/app.blade.php`
- Modify: `routes/web.php` (SPA catch-all except `api/*`, `sanctum/*`), `vite.config.js` (vue plugin), `resources/css/app.css` (tailwindcss-primeui), `package.json`

**Interfaces:**
- Consumes: API from Tasks 2–3.
- `http.js`: axios instance `withCredentials`, `withXSRFToken`, base `/api/v1`; 401 → router push `/login`; calls `/sanctum/csrf-cookie` before login.
- `useLiveSearch(id: Ref<number>) -> { search: Ref, connected: Ref<boolean> }` — EventSource on `/api/v1/searches/{id}/stream`, updates on `progress` events, closes when status terminal.
- Views: Login (PrimeVue InputText/Password/Button, 422 field errors shown); Searches (DataTable of searches + "New demo job" Dialog with steps InputNumber 1–100, button hidden without `searches.run`); SearchDetail (ProgressBar `done/total`, status Tag, error Message).
- PrimeVue configured with Aura preset (free); no premium components — **no license key needed in Phase 0**.

- [ ] Step 1: Install `vue vue-router pinia primevue @primeuix/themes primeicons tailwindcss-primeui @vitejs/plugin-vue`; wire Vite.
- [ ] Step 2: Implement views/stores/composable.
- [ ] Step 3: `npm run build` → succeeds with no errors. Commit.

### Task 6: CI + end-to-end gate

**Files:**
- Create: `.github/workflows/ci.yml`, `README.md` (dev setup: compose up, migrate, seed, worker, Laragon URL)

**Interfaces:**
- CI job: service `postgis/postgis:17-3.5` with `leadforge_test` + extensions; setup PHP 8.3 + pdo_pgsql; `composer install`; `php artisan migrate --env=testing`; `php artisan test`; setup Python 3.12; `pip install -e workers[dev]`; `pytest workers/tests`; setup Node; `npm ci && npm run build`.

- [ ] Step 1: Write CI and README.
- [ ] Step 2: Local full run: `php artisan test` PASS, worker pytest PASS, `npm run build` PASS.
- [ ] Step 3: **Gate (live):** `docker compose up -d` (db, redis, worker); `php artisan migrate --seed`; open `http://lead-finder-tool.test`, log in as admin, create demo job (steps 10, step_seconds 1) → progress bar moves 0→10 live → status done. Then: create a job, `docker compose stop worker` mid-run, start it again after 60+ s → job resumes (lease reclaim) and finishes. Log in as viewer → no "New demo job" button; POST returns 403.
- [ ] Step 4: Commit.
