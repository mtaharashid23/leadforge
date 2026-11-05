<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Schema;

/**
 * Laravel ↔ Python contract (spec §12). Python workers read/write these tables but never migrate them.
 * Status values are mirrored in contracts/job-types.json and workers/leadforge/runner/queue.py.
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::create('searches', function (Blueprint $table) {
            $table->id();
            $table->foreignId('workspace_id')->constrained()->cascadeOnDelete();
            $table->foreignId('user_id')->nullable()->constrained()->nullOnDelete();
            $table->string('type', 32);
            $table->jsonb('params')->default('{}');
            $table->string('status', 16)->default('queued');
            $table->jsonb('progress')->default('{"done":0,"total":0,"message":null}');
            $table->text('error')->nullable();
            $table->timestampTz('started_at', 6)->nullable();
            $table->timestampTz('finished_at', 6)->nullable();
            $table->timestampsTz(6);
            $table->index(['workspace_id', 'id']);
        });
        DB::statement("ALTER TABLE searches ADD CONSTRAINT searches_status_check CHECK (status IN ('queued','running','done','failed','cancelled'))");

        Schema::create('worker_jobs', function (Blueprint $table) {
            $table->id();
            $table->foreignId('workspace_id')->constrained()->cascadeOnDelete();
            $table->foreignId('search_id')->nullable()->constrained()->cascadeOnDelete();
            $table->string('type', 64);
            $table->jsonb('payload')->default('{}');
            $table->string('status', 16)->default('queued');
            $table->smallInteger('priority')->default(100);
            $table->integer('attempts')->default(0);
            $table->integer('max_attempts')->default(5);
            $table->timestampTz('run_after', 6)->useCurrent();
            $table->string('locked_by', 64)->nullable();
            $table->timestampTz('locked_until', 6)->nullable();
            $table->text('last_error')->nullable();
            $table->string('idempotency_key')->nullable()->unique();
            $table->timestampsTz(6);
        });
        DB::statement("ALTER TABLE worker_jobs ADD CONSTRAINT worker_jobs_status_check CHECK (status IN ('queued','running','done','failed','dead'))");
        DB::statement("CREATE INDEX worker_jobs_queued_idx ON worker_jobs (priority, id) WHERE status = 'queued'");
        DB::statement("CREATE INDEX worker_jobs_lease_idx ON worker_jobs (locked_until) WHERE status = 'running'");
    }

    public function down(): void
    {
        Schema::dropIfExists('worker_jobs');
        Schema::dropIfExists('searches');
    }
};
