<?php

namespace Tests\Feature;

use App\Models\Search;
use App\Models\WorkerJob;
use Illuminate\Foundation\Testing\RefreshDatabase;
use Illuminate\Support\Facades\DB;
use Tests\Concerns\CreatesLeads;
use Tests\Concerns\CreatesWorkspaceUsers;
use Tests\TestCase;

class SavedSearchApiTest extends TestCase
{
    use CreatesLeads, CreatesWorkspaceUsers, RefreshDatabase;

    private function body(array $over = []): array
    {
        return array_merge(['name' => 'Istanbul bakeries', 'frequency' => 'weekly', 'params' => [
            'keywords' => ['Bakery'], 'lat' => 41.01, 'lng' => 28.97, 'radius_km' => 2, 'country' => 'tr', 'sources' => ['maps', 'osm'],
        ]], $over);
    }

    public function test_store_saves_normalised_params_and_starts_the_first_run(): void
    {
        $owner = $this->makeUser('owner');

        $res = $this->actingAs($owner)->spa()->postJson('/api/v1/saved-searches', $this->body())->assertCreated();

        $saved = DB::table('saved_searches')->sole();
        $params = json_decode($saved->params, true);
        $this->assertSame(['bakery'], $params['keywords']);
        $this->assertSame('TR', $params['country']);
        $this->assertArrayNotHasKey('profile', $params);
        $this->assertTrue(DB::selectOne('SELECT next_run_at > now() + interval \'6 days\' AS later FROM saved_searches')->later);
        $first = Search::findOrFail($res->json('data.first_search.id'));
        $this->assertSame($saved->id, $first->saved_search_id);
        $this->assertSame($first->id, $saved->last_search_id);
        $this->assertSame(1, WorkerJob::where('search_id', $first->id)->where('type', 'search.orchestrate')->count());

        $this->actingAs($owner)->spa()->getJson('/api/v1/saved-searches')->assertOk()->assertJsonPath('data.0.frequency', 'weekly')
            ->assertJsonPath('data.0.last_search.id', $first->id);
    }

    public function test_validation_pause_run_now_and_delete(): void
    {
        $owner = $this->makeUser('owner');
        $this->actingAs($owner)->spa()->postJson('/api/v1/saved-searches', $this->body(['frequency' => 'hourly']))->assertStatus(422);
        $id = $this->actingAs($owner)->spa()->postJson('/api/v1/saved-searches', $this->body())->json('data.id');

        $this->actingAs($owner)->spa()->patchJson("/api/v1/saved-searches/{$id}", ['active' => false])->assertOk();
        $this->assertFalse((bool) DB::table('saved_searches')->value('active'));
        $this->actingAs($owner)->spa()->postJson("/api/v1/saved-searches/{$id}/run")->assertStatus(202);
        $this->assertTrue((bool) DB::selectOne('SELECT active AND next_run_at <= now() AS due FROM saved_searches')->due);
        $this->actingAs($owner)->spa()->deleteJson("/api/v1/saved-searches/{$id}")->assertNoContent();
        $this->assertSame(0, DB::table('saved_searches')->count());
        $this->assertSame(1, Search::count()); // the run already made stays
    }

    public function test_notifications_and_new_only_filter(): void
    {
        $owner = $this->makeUser('owner');
        $id = $this->actingAs($owner)->spa()->postJson('/api/v1/saved-searches', $this->body())->json('data.id');
        $search = Search::where('saved_search_id', $id)->sole();
        $old = $this->makeBusiness($search, ['name' => 'Old Bakery']);
        $new = $this->makeBusiness($search, ['name' => 'New Bakery']);
        DB::table('search_business')->where('business_id', $new->id)->update(['is_new' => true]);
        $search->forceFill(['status' => 'done', 'finished_at' => now(), 'progress' => ['new_count' => 1]])->save();

        $this->actingAs($owner)->spa()->getJson('/api/v1/notifications')->assertOk()->assertJsonPath('meta.count', 1)
            ->assertJsonPath('data.0.new_count', 1);
        $this->actingAs($owner)->spa()->getJson("/api/v1/searches/{$search->id}/leads?new_only=1")->assertJsonCount(1, 'data')
            ->assertJsonPath('data.0.name', 'New Bakery');
        $this->actingAs($owner)->spa()->getJson("/api/v1/searches/{$search->id}")->assertOk(); // opening it clears the notice
        $this->actingAs($owner)->spa()->getJson('/api/v1/notifications')->assertJsonPath('meta.count', 0);
        unset($old);
    }

    private function changeFixture(): array
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $watched = $this->makeBusiness($search, ['name' => 'Watched Co', 'status' => 'contacted']);
        $other = $this->makeBusiness($search, ['name' => 'Not In Pipeline']);
        $sig = fn ($b) => DB::table('business_signals')->insertGetId(['workspace_id' => $search->workspace_id, 'business_id' => $b->id,
            'kind' => 'site_changed', 'source' => 'watch', 'evidence_key' => uniqid(), 'observed_at' => now(), 'detected_at' => now(),
            'summary' => 'Website rebuilt: WordPress → Shopify', 'data' => '{}']);
        $id = $sig($watched);
        $sig($other);

        return [$owner, $search, $id];
    }

    public function test_changes_on_pipeline_leads_are_notified_until_seen(): void
    {
        [$owner, $search, $id] = $this->changeFixture();

        $this->actingAs($owner)->spa()->getJson('/api/v1/notifications')->assertOk()->assertJsonPath('meta.count', 1)
            ->assertJsonPath('changes.0.name', 'Watched Co')->assertJsonPath('changes.0.search_id', $search->id)
            ->assertJsonPath('changes.0.summary', 'Website rebuilt: WordPress → Shopify');
        $this->actingAs($owner)->spa()->postJson('/api/v1/notifications/seen', ['signal_ids' => [$id]])->assertOk()->assertJsonPath('data.marked', 1);
        $this->actingAs($owner)->spa()->getJson('/api/v1/notifications')->assertJsonPath('meta.count', 0);
    }

    public function test_another_workspace_neither_sees_nor_clears_changes(): void
    {
        [, , $id] = $this->changeFixture();
        $intruder = $this->makeUser('owner');

        $this->actingAs($intruder)->spa()->getJson('/api/v1/notifications')->assertOk()->assertJsonPath('meta.count', 0);
        $this->actingAs($intruder)->spa()->postJson('/api/v1/notifications/seen', ['signal_ids' => [$id]])->assertOk()->assertJsonPath('data.marked', 0);
        $this->assertNull(DB::table('business_signals')->where('id', $id)->value('seen_at'));
    }

    public function test_viewer_cannot_schedule_and_other_workspaces_get_404(): void
    {
        $owner = $this->makeUser('owner');
        $viewer = $this->makeUser('viewer', \App\Models\Workspace::find($owner->current_workspace_id));
        $this->actingAs($viewer)->spa()->postJson('/api/v1/saved-searches', $this->body())->assertForbidden();
    }

    public function test_saved_searches_are_tenant_scoped(): void
    {
        $other = $this->makeUser('owner');
        $id = DB::table('saved_searches')->insertGetId(['workspace_id' => $other->current_workspace_id, 'name' => 'x', 'params' => '{}',
            'frequency' => 'daily', 'next_run_at' => now(), 'created_at' => now(), 'updated_at' => now()]);

        $this->actingAs($this->makeUser('owner'))->spa()->postJson("/api/v1/saved-searches/{$id}/run")->assertNotFound();
    }
}
