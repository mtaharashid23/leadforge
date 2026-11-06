<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/**
 * Dated, evidence-linked buying signals (spec §10 Timing, §19 Phase 4): hiring, newly opened, new domain,
 * website changed, public reviews, closed. One row per piece of evidence; workers upsert by evidence_key.
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::create('business_signals', function (Blueprint $t) {
            $t->id();
            $t->foreignId('workspace_id')->constrained()->cascadeOnDelete();
            $t->foreignId('business_id')->constrained()->cascadeOnDelete();
            $t->string('kind', 32);            // hiring, new_listing, new_domain, reviews, site_changed, closed, new_company
            $t->string('source', 32);          // site, ats:greenhouse, fsq, osm, rdap, rerun, watch, ...
            $t->string('evidence_key', 191);   // what makes this piece of evidence unique (URL, job id, date...)
            $t->timestampTz('observed_at')->nullable(); // when it happened (job posted, listing created); null = undated
            $t->timestampTz('detected_at')->useCurrent();
            $t->text('evidence_url')->nullable();
            $t->string('summary', 255);
            $t->jsonb('data')->default('{}');
            $t->unique(['business_id', 'kind', 'source', 'evidence_key']);
            $t->index(['workspace_id', 'kind']);
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('business_signals');
    }
};
