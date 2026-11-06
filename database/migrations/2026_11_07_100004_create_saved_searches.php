<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Schema;

/**
 * Saved searches that re-run on a schedule (spec §19 Phase 3). The worker starts due runs; each run marks
 * the businesses it found for the first time (search_business.is_new), so a re-run can show only new ones.
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::create('saved_searches', function (Blueprint $table) {
            $table->id();
            $table->foreignId('workspace_id')->constrained()->cascadeOnDelete();
            $table->foreignId('user_id')->nullable()->constrained()->nullOnDelete();
            $table->string('name', 120);
            $table->jsonb('params');
            $table->foreignId('profile_id')->nullable()->constrained('niche_profiles')->nullOnDelete();
            $table->string('frequency', 8);
            $table->boolean('active')->default(true);
            $table->timestampTz('next_run_at', 6);
            $table->foreignId('last_search_id')->nullable()->constrained('searches')->nullOnDelete();
            $table->timestampsTz(6);
            $table->index(['active', 'next_run_at']);
        });
        DB::statement("ALTER TABLE saved_searches ADD CONSTRAINT saved_searches_frequency_check CHECK (frequency IN ('daily','weekly','monthly'))");

        Schema::table('searches', function (Blueprint $table) {
            $table->foreignId('saved_search_id')->nullable()->constrained('saved_searches')->nullOnDelete();
            $table->timestampTz('viewed_at', 6)->nullable();
        });
        Schema::table('search_business', function (Blueprint $table) {
            $table->boolean('is_new')->default(false);
        });
    }

    public function down(): void
    {
        Schema::table('search_business', fn (Blueprint $t) => $t->dropColumn('is_new'));
        Schema::table('searches', function (Blueprint $t) {
            $t->dropConstrainedForeignId('saved_search_id');
            $t->dropColumn('viewed_at');
        });
        Schema::dropIfExists('saved_searches');
    }
};
