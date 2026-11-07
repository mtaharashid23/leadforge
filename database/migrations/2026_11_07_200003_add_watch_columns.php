<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/**
 * Change monitoring (Phase 4 Task 5): what the website looked like at the last crawl (title, tech, audit
 * issues, contacts, reachability) so the next crawl can say what changed; when a pipeline lead was last
 * re-checked; and whether the user has seen a change notification.
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::table('businesses', function (Blueprint $t) {
            $t->jsonb('site_fingerprint')->nullable();
            $t->timestampTz('watch_checked_at')->nullable();
        });
        Schema::table('business_signals', fn (Blueprint $t) => $t->timestampTz('seen_at')->nullable());
    }

    public function down(): void
    {
        Schema::table('business_signals', fn (Blueprint $t) => $t->dropColumn('seen_at'));
        Schema::table('businesses', fn (Blueprint $t) => $t->dropColumn(['site_fingerprint', 'watch_checked_at']));
    }
};
