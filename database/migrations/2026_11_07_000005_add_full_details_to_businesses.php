<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/** Maps Full mode (spec §5.1 step 4): opening hours from the place page and when we last fetched them. */
return new class extends Migration
{
    public function up(): void
    {
        Schema::table('businesses', function (Blueprint $table) {
            $table->jsonb('hours')->nullable();
            $table->timestampTz('full_details_at', 6)->nullable();
        });
    }

    public function down(): void
    {
        Schema::table('businesses', function (Blueprint $table) {
            $table->dropColumn(['hours', 'full_details_at']);
        });
    }
};
