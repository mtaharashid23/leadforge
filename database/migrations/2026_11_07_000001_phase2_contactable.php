<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Schema;

/**
 * Phase 2 "contactable" (spec §7 stages 5–7, §8, §10, §23.1): email/phone verdicts, site tech +
 * audit, score v1 tier/confidence, Foursquare ids, and a shared DNS profile cache per domain.
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::table('business_contacts', function (Blueprint $table) {
            $table->string('origin', 16)->default('published');
            $table->jsonb('seen_in')->default('[]'); // every source that published this value (corroboration)
            $table->string('verdict', 16)->nullable();
            $table->decimal('confidence', 3, 2)->nullable();
            $table->jsonb('verify_detail')->default('{}');
            $table->timestampTz('verified_at', 6)->nullable();
        });
        DB::statement('UPDATE business_contacts SET seen_in = jsonb_build_array(source)');
        DB::statement("ALTER TABLE business_contacts ADD CONSTRAINT business_contacts_origin_check CHECK (origin IN ('published','guessed'))");
        DB::statement("ALTER TABLE business_contacts ADD CONSTRAINT business_contacts_verdict_check CHECK (verdict IS NULL OR verdict IN ('valid','valid_soft','likely_valid','risky','invalid','unknown','verified','plausible'))");

        Schema::table('businesses', function (Blueprint $table) {
            $table->jsonb('tech')->default('[]');
            $table->jsonb('site_audit')->default('{}');
            $table->string('email_verdict', 16)->nullable();
            $table->string('phone_verdict', 16)->nullable();
            $table->decimal('score_confidence', 3, 2)->nullable();
            $table->string('tier', 16)->nullable();
            $table->string('fsq_id', 64)->nullable();
        });
        DB::statement("ALTER TABLE businesses ADD CONSTRAINT businesses_tier_check CHECK (tier IS NULL OR tier IN ('strong','promising','plausible','low'))");
        DB::statement('CREATE UNIQUE INDEX businesses_ws_fsq_uniq ON businesses (workspace_id, fsq_id) WHERE fsq_id IS NOT NULL');
        DB::statement('CREATE INDEX businesses_ws_tier ON businesses (workspace_id, tier)');

        // Public DNS facts, shared across workspaces like source_records (spec §8 "domain-level result cache").
        Schema::create('domain_email_profiles', function (Blueprint $table) {
            $table->id();
            $table->string('domain')->unique();
            $table->string('status', 16);
            $table->jsonb('mx')->default('[]');
            $table->boolean('null_mx')->default(false);
            $table->boolean('accepts_mail')->default(false);
            $table->string('provider', 32)->nullable();
            $table->boolean('catch_all')->nullable();
            $table->timestampTz('checked_at', 6)->useCurrent();
        });
        DB::statement("ALTER TABLE domain_email_profiles ADD CONSTRAINT domain_email_profiles_status_check CHECK (status IN ('ok','no_domain','no_mail'))");
    }

    public function down(): void
    {
        Schema::dropIfExists('domain_email_profiles');
        DB::statement('DROP INDEX IF EXISTS businesses_ws_tier');
        DB::statement('DROP INDEX IF EXISTS businesses_ws_fsq_uniq');
        DB::statement('ALTER TABLE businesses DROP CONSTRAINT IF EXISTS businesses_tier_check');
        Schema::table('businesses', function (Blueprint $table) {
            $table->dropColumn(['tech', 'site_audit', 'email_verdict', 'phone_verdict', 'score_confidence', 'tier', 'fsq_id']);
        });
        DB::statement('ALTER TABLE business_contacts DROP CONSTRAINT IF EXISTS business_contacts_verdict_check');
        DB::statement('ALTER TABLE business_contacts DROP CONSTRAINT IF EXISTS business_contacts_origin_check');
        Schema::table('business_contacts', function (Blueprint $table) {
            $table->dropColumn(['origin', 'seen_in', 'verdict', 'confidence', 'verify_detail', 'verified_at']);
        });
    }
};
