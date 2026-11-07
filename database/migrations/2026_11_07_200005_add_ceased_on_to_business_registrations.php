<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/**
 * Dissolution date for registry rows with outcome "dissolved": the lead's exact name at its exact postcode
 * is a company the registry has closed, so the listing is probably out of date (live: Leeds florists).
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::table('business_registrations', function (Blueprint $t) {
            $t->date('ceased_on')->nullable()->after('incorporated_on');
        });
    }

    public function down(): void
    {
        Schema::table('business_registrations', function (Blueprint $t) {
            $t->dropColumn('ceased_on');
        });
    }
};
