<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Schema;

/**
 * Phase 1 lead data (spec §11, §23.5). source_records is a shared cache of public data;
 * businesses and everything below them are per-workspace.
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::create('source_records', function (Blueprint $table) {
            $table->id();
            $table->string('source', 32);
            $table->string('source_id', 191);
            $table->jsonb('payload');
            $table->string('parser_version', 32)->nullable();
            $table->timestampTz('fetched_at', 6)->useCurrent();
            $table->unique(['source', 'source_id']);
        });

        Schema::create('businesses', function (Blueprint $table) {
            $table->id();
            $table->foreignId('workspace_id')->constrained()->cascadeOnDelete();
            $table->string('stable_id', 32);
            $table->string('name');
            $table->string('name_norm');
            $table->string('primary_category')->nullable();
            $table->jsonb('categories')->default('[]');
            $table->text('address')->nullable();
            $table->double('lat')->nullable();
            $table->double('lng')->nullable();
            $table->geography('geog', subtype: 'point', srid: 4326)->nullable();
            $table->string('phone_e164', 20)->nullable();
            $table->text('website')->nullable();
            $table->string('domain')->nullable();
            $table->string('email')->nullable();
            $table->decimal('rating', 2, 1)->nullable();
            $table->integer('review_count')->nullable();
            $table->string('google_data_id', 64)->nullable();
            $table->string('google_place_id', 64)->nullable();
            $table->string('osm_id', 32)->nullable();
            $table->string('status', 16)->default('new');
            $table->smallInteger('score')->default(0);
            $table->jsonb('score_breakdown')->default('{}');
            $table->string('enrich_status', 16)->default('pending');
            $table->string('enrich_note')->nullable();
            $table->jsonb('provenance')->default('{}');
            $table->timestampTz('first_seen_at', 6)->useCurrent();
            $table->timestampTz('last_seen_at', 6)->useCurrent();
            $table->timestampsTz(6);
            $table->unique(['workspace_id', 'stable_id']);
            $table->index(['workspace_id', 'domain']);
            $table->index(['workspace_id', 'phone_e164']);
        });
        DB::statement("ALTER TABLE businesses ADD CONSTRAINT businesses_status_check CHECK (status IN ('new','contacted','replied','won','lost','suppressed'))");
        DB::statement("ALTER TABLE businesses ADD CONSTRAINT businesses_enrich_check CHECK (enrich_status IN ('pending','done','skipped','failed'))");
        DB::statement('CREATE UNIQUE INDEX businesses_ws_google_uniq ON businesses (workspace_id, google_data_id) WHERE google_data_id IS NOT NULL');
        DB::statement('CREATE UNIQUE INDEX businesses_ws_osm_uniq ON businesses (workspace_id, osm_id) WHERE osm_id IS NOT NULL');
        DB::statement('CREATE INDEX businesses_geog_gist ON businesses USING gist (geog)');
        DB::statement('CREATE INDEX businesses_name_trgm ON businesses USING gin (name_norm gin_trgm_ops)');

        Schema::create('search_business', function (Blueprint $table) {
            $table->foreignId('search_id')->constrained()->cascadeOnDelete();
            $table->foreignId('business_id')->constrained()->cascadeOnDelete();
            $table->primary(['search_id', 'business_id']);
            $table->index('business_id');
        });

        Schema::create('business_sources', function (Blueprint $table) {
            $table->foreignId('business_id')->constrained()->cascadeOnDelete();
            $table->foreignId('source_record_id')->constrained()->cascadeOnDelete();
            $table->primary(['business_id', 'source_record_id']);
        });

        Schema::create('business_contacts', function (Blueprint $table) {
            $table->id();
            $table->foreignId('business_id')->constrained()->cascadeOnDelete();
            $table->string('kind', 16);
            $table->string('value');
            $table->string('label', 32)->nullable();
            $table->string('source', 32);
            $table->text('source_url')->nullable();
            $table->timestampTz('checked_at', 6)->useCurrent();
            $table->unique(['business_id', 'kind', 'value']);
        });
        DB::statement("ALTER TABLE business_contacts ADD CONSTRAINT business_contacts_kind_check CHECK (kind IN ('email','phone','whatsapp','social','website'))");

        Schema::create('grid_cells', function (Blueprint $table) {
            $table->id();
            $table->foreignId('search_id')->constrained()->cascadeOnDelete();
            $table->foreignId('parent_id')->nullable()->constrained('grid_cells')->cascadeOnDelete();
            $table->string('query');
            $table->double('lat');
            $table->double('lng');
            $table->smallInteger('zoom');
            $table->double('size_m');
            $table->smallInteger('depth')->default(0);
            $table->string('status', 16)->default('queued');
            $table->integer('result_count')->nullable();
            $table->string('note')->nullable();
            $table->timestampsTz(6);
            $table->index(['search_id', 'status']);
        });
        DB::statement("ALTER TABLE grid_cells ADD CONSTRAINT grid_cells_status_check CHECK (status IN ('queued','done','split','blocked','failed'))");

        Schema::create('suppression_entries', function (Blueprint $table) {
            $table->id();
            $table->foreignId('workspace_id')->constrained()->cascadeOnDelete();
            $table->string('kind', 16);
            $table->char('value_hash', 64);
            $table->string('reason')->nullable();
            $table->foreignId('user_id')->nullable()->constrained()->nullOnDelete();
            $table->timestampTz('created_at', 6)->useCurrent();
            $table->unique(['workspace_id', 'kind', 'value_hash']);
        });
        DB::statement("ALTER TABLE suppression_entries ADD CONSTRAINT suppression_kind_check CHECK (kind IN ('domain','email','phone'))");
    }

    public function down(): void
    {
        foreach (['suppression_entries', 'grid_cells', 'business_contacts', 'business_sources', 'search_business', 'businesses', 'source_records'] as $t) {
            Schema::dropIfExists($t);
        }
    }
};
