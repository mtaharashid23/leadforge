<?php

namespace Tests\Feature;

use Illuminate\Process\PendingProcess;
use Illuminate\Support\Facades\Process;
use Tests\TestCase;

class OsmRegionsCommandTest extends TestCase
{
    public function test_add_downloads_then_rebuilds_overpass_in_order(): void
    {
        Process::fake();

        $this->artisan('leadforge:osm-regions', ['action' => 'add', 'regions' => ['asia/gcc-states']])->assertSuccessful();

        $ran = [];
        Process::assertRanTimes(function (PendingProcess $p) use (&$ran) {
            $ran[] = implode(' ', (array) $p->command);

            return true;
        }, 4);
        $this->assertStringContainsString('scripts/osm_regions.py', $ran[0]);
        $this->assertStringContainsString('asia/gcc-states', $ran[0]);
        $this->assertStringContainsString('stop overpass', $ran[1]);
        $this->assertStringContainsString('/db/init_done', $ran[2]); // without removing the marker nothing rebuilds
        $this->assertStringContainsString('up -d overpass', $ran[3]);
    }

    public function test_rejects_bad_region_ids_and_empty_sets(): void
    {
        Process::fake();

        $this->artisan('leadforge:osm-regions', ['action' => 'add', 'regions' => ['../etc/passwd']])->assertExitCode(2);
        $this->artisan('leadforge:osm-regions', ['action' => 'set', 'regions' => []])->assertExitCode(2);
        $this->artisan('leadforge:osm-regions', ['action' => 'bogus'])->assertExitCode(2);
        Process::assertNothingRan();
    }
}
