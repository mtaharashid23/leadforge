<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/**
 * A lead's entry in a public company registry (Phase 4 Task 7; Companies House first). One row per lead:
 * the matched company, or a "no match" row so the registry is not asked again for 90 days. Tenant data,
 * because the match belongs to one workspace's lead; every field keeps the registry page and fetch date.
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::create('business_registrations', function (Blueprint $t) {
            $t->id();
            $t->foreignId('workspace_id')->constrained()->cascadeOnDelete();
            $t->foreignId('business_id')->unique()->constrained()->cascadeOnDelete();
            $t->string('registry', 32);                 // companies_house
            $t->string('outcome', 16);                  // matched, no_match, ambiguous, error
            $t->string('company_number', 32)->nullable();
            $t->string('legal_name', 255)->nullable();
            $t->string('company_status', 32)->nullable();   // registry wording: active, liquidation…
            $t->string('company_type', 64)->nullable();
            $t->date('incorporated_on')->nullable();
            $t->jsonb('sic_codes')->default('[]');      // [{code, label}]
            $t->text('registered_address')->nullable();
            $t->string('match_reason', 64)->nullable(); // how the lead was tied to the company
            $t->text('source_url')->nullable();         // public registry page
            $t->timestampTz('fetched_at');
            $t->timestampsTz();
            $t->index(['workspace_id', 'company_number']);
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('business_registrations');
    }
};
