<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/**
 * Shared cache of Overpass answers (public OSM data, ODbL), keyed by the query text. Fresh for 7 days;
 * served stale (up to 30 days) only when every Overpass endpoint is down (spec §29.1 backlog 2).
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::create('overpass_cache', function (Blueprint $table) {
            $table->char('query_hash', 64)->primary();
            $table->jsonb('body');
            $table->string('endpoint');
            $table->integer('elements');
            $table->timestampTz('fetched_at', 6)->useCurrent();
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('overpass_cache');
    }
};
