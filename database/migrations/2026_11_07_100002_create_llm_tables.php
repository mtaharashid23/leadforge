<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/**
 * Free-AI gateway bookkeeping (spec §27): a result cache so the same prompt is never paid twice,
 * a usage log per call, AI fit judgements on leads, and keyword suggestions on profiles.
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::create('llm_cache', function (Blueprint $table) {
            $table->id();
            $table->string('task', 32);
            $table->string('model', 120);
            $table->char('prompt_hash', 64);
            $table->jsonb('output');
            $table->timestampTz('created_at', 6)->useCurrent();
            $table->unique(['task', 'model', 'prompt_hash']);
        });

        Schema::create('llm_usage', function (Blueprint $table) {
            $table->id();
            $table->foreignId('workspace_id')->nullable()->constrained()->nullOnDelete();
            $table->string('task', 32);
            $table->string('provider', 32);
            $table->string('model', 120);
            $table->integer('prompt_tokens')->nullable();
            $table->integer('completion_tokens')->nullable();
            $table->integer('latency_ms')->nullable();
            $table->boolean('cached')->default(false);
            $table->boolean('ok');
            $table->string('error', 200)->nullable();
            $table->timestampTz('created_at', 6)->useCurrent();
            $table->index(['created_at']);
        });

        Schema::table('businesses', function (Blueprint $table) {
            $table->jsonb('ai_fit')->nullable();
        });
        Schema::table('niche_profiles', function (Blueprint $table) {
            $table->jsonb('suggestions')->nullable();
        });
    }

    public function down(): void
    {
        Schema::table('niche_profiles', fn (Blueprint $t) => $t->dropColumn('suggestions'));
        Schema::table('businesses', fn (Blueprint $t) => $t->dropColumn('ai_fit'));
        Schema::dropIfExists('llm_usage');
        Schema::dropIfExists('llm_cache');
    }
};
