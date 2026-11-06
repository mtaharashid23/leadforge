<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/**
 * Niche profiles (spec §6): what the user sells and who buys it. A search copies its profile into
 * params.profile, so old searches stay reproducible after the profile is edited.
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::create('niche_profiles', function (Blueprint $table) {
            $table->id();
            $table->foreignId('workspace_id')->constrained()->cascadeOnDelete();
            $table->string('slug', 64);
            $table->string('name', 120);
            $table->string('offer', 200)->nullable();
            $table->text('ideal_customer')->nullable();
            $table->jsonb('keywords')->default('[]');
            $table->jsonb('synonyms')->default('[]');
            $table->jsonb('exclusions')->default('[]');
            $table->jsonb('need_signals')->default('[]');
            $table->boolean('is_preset')->default(false);
            $table->unsignedInteger('version')->default(1);
            $table->timestampsTz(6);
            $table->unique(['workspace_id', 'slug']);
        });

        Schema::table('searches', function (Blueprint $table) {
            $table->foreignId('profile_id')->nullable()->constrained('niche_profiles')->nullOnDelete();
        });
    }

    public function down(): void
    {
        Schema::table('searches', function (Blueprint $table) {
            $table->dropConstrainedForeignId('profile_id');
        });
        Schema::dropIfExists('niche_profiles');
    }
};
