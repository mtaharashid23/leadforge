# LeadForge — notes for agents

- Start here: `docs/STATUS.md` (where the project stands, every open item) and `docs/agent-notes/` (working agreements with the user, copied from Claude Code memory). The project moved to the user's home PC after Phase 4; setup and what was carried over: `docs/HOME-PC-SETUP.md`.
- Read `docs/LEADFORGE-ARCHITECTURE.md` (spec) before changing behaviour; the current phase plan lives in `docs/superpowers/plans/`.
- Principles that are not negotiable: public business data only; never evade blocks (no CAPTCHA solving, fingerprint spoofing, proxy hopping on block); every field keeps source + date; free/self-built by default, paid services only behind feature flags.
- Laravel migrations own all DDL. Python workers (`workers/leadforge`) read/write tables but never migrate. Job types and statuses: `contracts/job-types.json`.
- Every tenant-owned row has `workspace_id`, stamped server-side, never mass-assignable. Every API route gets a `can:<permission>` gate (see `app/Support/Permissions.php`) in the same change that adds it.
- PHP binary on the work PC: `C:\laragon\bin\php\php-8.3.30-Win32-vs16-x64\php.exe` (not on PATH by default); on another machine check the Laragon path first. Postgres runs in Docker on host port 5433, Redis on 6380.
- Before any destructive database command, confirm the target database (`.env.testing` → `leadforge_test`, `.env` → `leadforge`); `--env=testing` once wiped the dev data.
- Live tests: a new niche and city every time. Commit freely, push only at the end of a phase or when the user says "push".
- Tests: `php artisan test` (uses `leadforge_test`), then worker tests in Docker (see README).
- Frontend: Vue 3 + PrimeVue (Aura preset). Ask the user for the PrimeVue/PrimeBlocks license key only when a premium component is actually needed.
- The user communicates in Roman Urdu.
