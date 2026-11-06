<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Schema;

/** Where leads can be sent (spec §19 Phase 3 exports). `config` holds secrets and is encrypted by Laravel. */
return new class extends Migration
{
    public function up(): void
    {
        Schema::create('integrations', function (Blueprint $table) {
            $table->id();
            $table->foreignId('workspace_id')->constrained()->cascadeOnDelete();
            $table->string('kind', 16);
            $table->string('name', 80);
            $table->text('config');
            $table->boolean('active')->default(true);
            $table->timestampTz('last_used_at', 6)->nullable();
            $table->string('last_result', 200)->nullable();
            $table->timestampsTz(6);
        });
        DB::statement("ALTER TABLE integrations ADD CONSTRAINT integrations_kind_check CHECK (kind IN ('webhook','sheets','hubspot','pipedrive','instantly'))");
    }

    public function down(): void
    {
        Schema::dropIfExists('integrations');
    }
};
