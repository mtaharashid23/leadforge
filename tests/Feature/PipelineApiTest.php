<?php

namespace Tests\Feature;

use Illuminate\Foundation\Testing\RefreshDatabase;
use Illuminate\Support\Facades\DB;
use Tests\Concerns\CreatesLeads;
use Tests\Concerns\CreatesWorkspaceUsers;
use Tests\TestCase;

class PipelineApiTest extends TestCase
{
    use CreatesLeads, CreatesWorkspaceUsers, RefreshDatabase;

    public function test_columns_group_kept_and_worked_leads(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $kept = $this->makeBusiness($search, ['name' => 'Kept Co', 'score' => 80]);
        $plain = $this->makeBusiness($search, ['name' => 'Plain Co']);
        $contacted = $this->makeBusiness($search, ['name' => 'Called Co', 'status' => 'contacted']);
        $won = $this->makeBusiness($search, ['name' => 'Won Co', 'status' => 'won']);
        DB::table('lead_feedback')->insert(['workspace_id' => $search->workspace_id, 'business_id' => $kept->id, 'label' => 'keep',
            'created_at' => now(), 'updated_at' => now()]);

        $res = $this->actingAs($owner)->spa()->getJson('/api/v1/pipeline')->assertOk();

        $this->assertSame(['Kept Co'], array_column($res->json('data.columns.shortlist'), 'name'));
        $this->assertSame(['Called Co'], array_column($res->json('data.columns.contacted'), 'name'));
        $this->assertSame(['Won Co'], array_column($res->json('data.columns.won'), 'name'));
        $this->assertSame(['shortlist' => 1, 'contacted' => 1, 'replied' => 0, 'won' => 1, 'lost' => 0], $res->json('data.counts'));
        $this->actingAs($owner)->spa()->getJson('/api/v1/pipeline?q=called')->assertJsonPath('data.counts.contacted', 1)->assertJsonPath('data.counts.won', 0);
        $this->assertNotContains($plain->id, array_column($res->json('data.columns.shortlist'), 'id'));
        unset($contacted, $won);
    }

    public function test_search_filter_keeps_only_that_searchs_leads(): void
    {
        $owner = $this->makeUser('owner');
        $first = $this->leadsSearchFor($owner);
        $second = $this->leadsSearchFor($owner, ['keywords' => ['bakery']]);
        $this->makeBusiness($first, ['name' => 'First Co', 'status' => 'contacted']);
        $this->makeBusiness($second, ['name' => 'Second Co', 'status' => 'contacted']);

        $res = $this->actingAs($owner)->spa()->getJson("/api/v1/pipeline?search_id={$second->id}")->assertOk();

        $this->assertSame(['Second Co'], array_column($res->json('data.columns.contacted'), 'name'));
        $this->assertSame(1, $res->json('data.counts.contacted'));
    }

    public function test_pipeline_is_tenant_scoped(): void
    {
        $search = $this->leadsSearchFor($this->makeUser('owner'));
        $this->makeBusiness($search, ['status' => 'contacted']);

        $this->actingAs($this->makeUser('owner'))->spa()->getJson('/api/v1/pipeline')->assertOk()->assertJsonPath('data.counts.contacted', 0);
    }
}
