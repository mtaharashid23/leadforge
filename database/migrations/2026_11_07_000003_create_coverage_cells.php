<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Schema;

/**
 * Coverage per area cell (spec §4.3, §23.2): how many businesses each source found, how much they
 * overlap, and a capture–recapture estimate with a band. An indicator, never a precise "% found".
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::create('coverage_cells', function (Blueprint $table) {
            $table->id();
            $table->foreignId('workspace_id')->constrained()->cascadeOnDelete();
            $table->foreignId('search_id')->constrained()->cascadeOnDelete();
            $table->double('lat');
            $table->double('lng');
            $table->double('size_m');
            $table->integer('found');
            $table->jsonb('by_source')->default('{}');
            $table->jsonb('pair_overlap')->default('{}');
            $table->integer('estimate')->nullable();
            $table->decimal('coverage', 4, 3)->nullable();
            $table->string('band', 16);
            $table->string('basis')->nullable();
            $table->timestampTz('computed_at', 6)->useCurrent();
            $table->index('search_id');
        });
        DB::statement("ALTER TABLE coverage_cells ADD CONSTRAINT coverage_cells_band_check CHECK (band IN ('high','medium','low','insufficient','empty'))");
    }

    public function down(): void
    {
        Schema::dropIfExists('coverage_cells');
    }
};
