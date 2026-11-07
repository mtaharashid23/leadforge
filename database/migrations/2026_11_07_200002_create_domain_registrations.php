<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/**
 * Public RDAP registration dates per domain (Phase 4 "new website" signal). Shared cache, not tenant data:
 * the same public fact for every workspace, refreshed after 180 days.
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::create('domain_registrations', function (Blueprint $t) {
            $t->string('domain', 255)->primary();
            $t->timestampTz('registered_at')->nullable();
            $t->string('status', 16);            // ok, unknown (registry has no RDAP / no date), error
            $t->text('source_url')->nullable();  // the RDAP document the date came from
            $t->timestampTz('fetched_at');
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('domain_registrations');
    }
};
