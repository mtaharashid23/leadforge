---
name: db-safety-check-target
description: "Before any destructive artisan DB command, confirm which database it hits; --env=testing once wiped the dev DB"
metadata:
  type: feedback
---

Never run `migrate:fresh`, `migrate:refresh`, `migrate:rollback`, `db:wipe` or similar without first confirming the
target database (e.g. `php artisan tinker --env=X --execute="echo DB::connection()->getDatabaseName();"`).

**Why:** On 2026-11-07 `php artisan migrate:fresh --env=testing --force` ran against the dev DB `leadforge` because
no `.env.testing` existed (Laravel falls back to `.env`). All Phase 1 gate leads/searches were lost (no backup);
accounts came back via `db:seed`. A `.env.testing` pointing only at `leadforge_test` now exists.

**How to apply:** For the test DB use `php artisan migrate --env=testing` (non-destructive) and verify the target
first. Before risky DB work on dev data, take a `pg_dump` into the scratchpad. Tell the user immediately if data is lost.
