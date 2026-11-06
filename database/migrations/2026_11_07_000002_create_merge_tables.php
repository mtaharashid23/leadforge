<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Schema;

/**
 * Fuzzy dedupe (spec §9 step 4): candidate pairs for review, an undoable merge log, and source-id
 * aliases so a merged-away listing found again by a later search resolves to the surviving lead.
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::create('merge_candidates', function (Blueprint $table) {
            $table->id();
            $table->foreignId('workspace_id')->constrained()->cascadeOnDelete();
            $table->foreignId('search_id')->nullable()->constrained()->nullOnDelete();
            $table->foreignId('business_a_id')->nullable()->constrained('businesses')->nullOnDelete();
            $table->foreignId('business_b_id')->nullable()->constrained('businesses')->nullOnDelete();
            $table->decimal('score', 4, 3);
            $table->jsonb('features')->default('{}');
            $table->string('status', 16)->default('pending');
            $table->foreignId('decided_by')->nullable()->constrained('users')->nullOnDelete();
            $table->timestampTz('decided_at', 6)->nullable();
            $table->timestampsTz(6);
            $table->index(['workspace_id', 'status']);
            $table->index(['search_id', 'status']);
        });
        DB::statement("ALTER TABLE merge_candidates ADD CONSTRAINT merge_candidates_status_check CHECK (status IN ('pending','merging','merged','auto_merged','rejected','superseded'))");
        // One row per unordered pair: the worker always stores the lower business id in business_a_id.
        DB::statement('CREATE UNIQUE INDEX merge_candidates_pair_uniq ON merge_candidates (workspace_id, business_a_id, business_b_id)');

        Schema::create('merge_log', function (Blueprint $table) {
            $table->id();
            $table->foreignId('workspace_id')->constrained()->cascadeOnDelete();
            $table->foreignId('survivor_id')->nullable()->constrained('businesses')->nullOnDelete();
            $table->unsignedBigInteger('merged_business_id');
            $table->foreignId('candidate_id')->nullable()->constrained('merge_candidates')->nullOnDelete();
            $table->foreignId('search_id')->nullable()->constrained()->nullOnDelete();
            $table->string('mode', 8);
            $table->decimal('score', 4, 3)->nullable();
            $table->jsonb('snapshot');
            $table->foreignId('user_id')->nullable()->constrained()->nullOnDelete();
            $table->timestampTz('created_at', 6)->useCurrent();
            $table->timestampTz('undone_at', 6)->nullable();
            $table->index(['workspace_id', 'created_at']);
        });
        DB::statement("ALTER TABLE merge_log ADD CONSTRAINT merge_log_mode_check CHECK (mode IN ('auto','manual'))");

        Schema::create('business_aliases', function (Blueprint $table) {
            $table->id();
            $table->foreignId('workspace_id')->constrained()->cascadeOnDelete();
            $table->string('source', 32);
            $table->string('source_id', 191);
            $table->foreignId('business_id')->constrained()->cascadeOnDelete();
            $table->foreignId('merge_log_id')->nullable()->constrained('merge_log')->cascadeOnDelete();
            $table->unique(['workspace_id', 'source', 'source_id']);
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('business_aliases');
        Schema::dropIfExists('merge_log');
        Schema::dropIfExists('merge_candidates');
    }
};
