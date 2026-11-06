<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Schema;

/**
 * Feedback learning (spec §10): one keep/maybe/reject label per lead and workspace, and the learned
 * feature weights per workspace (and per niche profile) that adjust scores by at most ±10.
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::create('lead_feedback', function (Blueprint $table) {
            $table->id();
            $table->foreignId('workspace_id')->constrained()->cascadeOnDelete();
            $table->foreignId('business_id')->constrained()->cascadeOnDelete();
            $table->foreignId('search_id')->nullable()->constrained()->nullOnDelete();
            $table->foreignId('profile_id')->nullable()->constrained('niche_profiles')->nullOnDelete();
            $table->string('label', 8);
            $table->jsonb('reasons')->default('[]');
            $table->foreignId('user_id')->nullable()->constrained()->nullOnDelete();
            $table->timestampsTz(6);
            $table->unique(['workspace_id', 'business_id']);
            $table->index(['workspace_id', 'profile_id']);
        });
        DB::statement("ALTER TABLE lead_feedback ADD CONSTRAINT lead_feedback_label_check CHECK (label IN ('keep','maybe','reject'))");

        Schema::create('feedback_models', function (Blueprint $table) {
            $table->id();
            $table->foreignId('workspace_id')->constrained()->cascadeOnDelete();
            $table->unsignedBigInteger('profile_id')->default(0); // 0 = whole workspace
            $table->integer('labels');
            $table->jsonb('weights')->default('{}');
            $table->jsonb('changes')->default('[]');
            $table->jsonb('suggested_exclusions')->default('[]');
            $table->timestampTz('updated_at', 6)->useCurrent();
            $table->unique(['workspace_id', 'profile_id']);
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('feedback_models');
        Schema::dropIfExists('lead_feedback');
    }
};
