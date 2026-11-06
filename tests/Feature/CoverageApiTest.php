<?php

namespace Tests\Feature;

use Illuminate\Foundation\Testing\RefreshDatabase;
use Illuminate\Support\Facades\DB;
use Tests\Concerns\CreatesLeads;
use Tests\Concerns\CreatesWorkspaceUsers;
use Tests\TestCase;

class CoverageApiTest extends TestCase
{
    use CreatesLeads, CreatesWorkspaceUsers, RefreshDatabase;

    public function test_returns_cells_summary_and_unsuppressed_points(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner, ['keywords' => ['gym']]);
        $search->forceFill(['progress' => ['coverage' => ['cells' => 1, 'band' => 'high', 'found' => 2]]])->save();
        DB::table('coverage_cells')->insert([
            'workspace_id' => $search->workspace_id, 'search_id' => $search->id, 'lat' => 24.86, 'lng' => 67.01, 'size_m' => 2000,
            'found' => 2, 'by_source' => json_encode(['google_maps' => 2, 'osm' => 1]), 'pair_overlap' => json_encode(['google_maps|osm' => 1]),
            'estimate' => null, 'coverage' => null, 'band' => 'insufficient', 'basis' => 'google_maps|osm overlap 1 < 3',
        ]);
        $this->makeBusiness($search, ['name' => 'Iron Gym', 'score' => 70, 'tier' => 'promising', 'domain' => 'irongym.pk']);
        $hidden = $this->makeBusiness($search, ['name' => 'Hidden Gym', 'domain' => 'hidden.pk']);
        $this->actingAs($owner)->spa()->postJson("/api/v1/leads/{$hidden->id}/suppress")->assertOk();

        $this->actingAs($owner)->spa()->getJson("/api/v1/searches/{$search->id}/coverage")
            ->assertOk()
            ->assertJsonPath('data.summary.band', 'high')
            ->assertJsonPath('data.cells.0.band', 'insufficient')
            ->assertJsonPath('data.cells.0.by_source.google_maps', 2)
            ->assertJsonPath('data.cells.0.estimate', null)
            ->assertJsonCount(1, 'data.points')
            ->assertJsonPath('data.points.0.name', 'Iron Gym')
            ->assertJsonPath('data.center.radius_km', 3);
    }

    public function test_is_tenant_scoped(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);

        $this->actingAs($this->makeUser('owner'))->spa()->getJson("/api/v1/searches/{$search->id}/coverage")->assertNotFound();
    }

    public function test_guest_is_unauthorized(): void
    {
        $search = $this->leadsSearchFor($this->makeUser('owner'));

        $this->getJson("/api/v1/searches/{$search->id}/coverage")->assertUnauthorized();
    }
}
