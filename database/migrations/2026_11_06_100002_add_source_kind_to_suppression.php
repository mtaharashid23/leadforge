<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Support\Facades\DB;

/**
 * 'source' suppresses a listing by its source id (google_maps:<data id>, osm:<type/id>), so an
 * erased lead without domain/email/phone is not re-created by the next search.
 */
return new class extends Migration
{
    public function up(): void
    {
        DB::statement('ALTER TABLE suppression_entries DROP CONSTRAINT suppression_kind_check');
        DB::statement("ALTER TABLE suppression_entries ADD CONSTRAINT suppression_kind_check CHECK (kind IN ('domain','email','phone','source'))");
    }

    public function down(): void
    {
        DB::statement("DELETE FROM suppression_entries WHERE kind = 'source'");
        DB::statement('ALTER TABLE suppression_entries DROP CONSTRAINT suppression_kind_check');
        DB::statement("ALTER TABLE suppression_entries ADD CONSTRAINT suppression_kind_check CHECK (kind IN ('domain','email','phone'))");
    }
};
