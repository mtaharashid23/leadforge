# LeadForge — notes for agents

- Read `docs/LEADFORGE-ARCHITECTURE.md` (spec) before changing behaviour; the current phase plan lives in `docs/superpowers/plans/`.
- Principles that are not negotiable: public business data only; never evade blocks (no CAPTCHA solving, fingerprint spoofing, proxy hopping on block); every field keeps source + date; free/self-built by default, paid services only behind feature flags.
- Laravel migrations own all DDL. Python workers (`workers/leadforge`) read/write tables but never migrate. Job types and statuses: `contracts/job-types.json`.
- Every tenant-owned row has `workspace_id`, stamped server-side, never mass-assignable. Every API route gets a `can:<permission>` gate (see `app/Support/Permissions.php`) in the same change that adds it.
- PHP binary on this machine: `C:\laragon\bin\php\php-8.3.30-Win32-vs16-x64\php.exe` (not on PATH by default). Postgres runs in Docker on host port 5433, Redis on 6380.
- Tests: `php artisan test` (uses `leadforge_test`), then worker tests in Docker (see README).
- Frontend: Vue 3 + PrimeVue (Aura preset). Ask the user for the PrimeVue/PrimeBlocks license key only when a premium component is actually needed.
- The user communicates in Roman Urdu.
