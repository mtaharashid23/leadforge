<?php

namespace Tests\Feature;

use App\Models\NicheProfile;
use App\Models\Search;
use Illuminate\Foundation\Testing\RefreshDatabase;
use Tests\Concerns\CreatesWorkspaceUsers;
use Tests\TestCase;

class ProfileApiTest extends TestCase
{
    use CreatesWorkspaceUsers, RefreshDatabase;

    private function payload(array $over = []): array
    {
        return array_merge([
            'name' => 'Dubai brokers', 'offer' => 'CRM for brokers',
            'keywords' => [' Real Estate Agency ', 'property'], 'synonyms' => ['estate agent'],
            'exclusions' => ['holiday homes'], 'need_signals' => ['site_issues', 'no_analytics'],
        ], $over);
    }

    public function test_listing_copies_presets_once_into_the_workspace(): void
    {
        $viewer = $this->makeUser('viewer');

        $first = $this->actingAs($viewer)->spa()->getJson('/api/v1/profiles')->assertOk()->json('data');
        $this->actingAs($viewer)->spa()->getJson('/api/v1/profiles')->assertOk();

        $this->assertCount(6, $first);
        $this->assertSame(6, NicheProfile::where('workspace_id', $viewer->current_workspace_id)->count());
        $this->assertContains('web-design', array_column($first, 'slug'));
    }

    public function test_owner_creates_and_updates_a_profile_and_version_increments(): void
    {
        $owner = $this->makeUser('owner');

        $res = $this->actingAs($owner)->spa()->postJson('/api/v1/profiles', $this->payload())->assertCreated();
        $res->assertJsonPath('data.keywords', ['real estate agency', 'property'])->assertJsonPath('data.slug', 'dubai-brokers');
        $id = $res->json('data.id');

        $this->actingAs($owner)->spa()->putJson("/api/v1/profiles/{$id}", $this->payload(['name' => 'Dubai brokers v2']))
            ->assertOk()->assertJsonPath('data.version', 2)->assertJsonPath('data.name', 'Dubai brokers v2');
    }

    public function test_validation_and_permissions(): void
    {
        $owner = $this->makeUser('owner');
        $this->actingAs($owner)->spa()->postJson('/api/v1/profiles', $this->payload(['need_signals' => ['mind_reading']]))->assertStatus(422);
        $this->actingAs($owner)->spa()->postJson('/api/v1/profiles', $this->payload(['keywords' => []]))->assertStatus(422);
    }

    public function test_member_cannot_manage_profiles(): void
    {
        $member = $this->makeUser('member');
        $this->actingAs($member)->spa()->postJson('/api/v1/profiles', $this->payload())->assertForbidden();
    }

    public function test_profiles_are_tenant_scoped(): void
    {
        $owner = $this->makeUser('owner');
        $profile = new NicheProfile;
        $profile->forceFill(['workspace_id' => $owner->current_workspace_id, 'slug' => 'mine', 'name' => 'Mine', 'keywords' => ['gym']])->save();
        $id = $profile->id;
        $intruder = $this->makeUser('owner');

        $this->actingAs($intruder)->spa()->getJson("/api/v1/profiles/{$id}")->assertNotFound();
        $this->actingAs($intruder)->spa()->putJson("/api/v1/profiles/{$id}", $this->payload())->assertNotFound();
        $this->actingAs($intruder)->spa()->postJson('/api/v1/searches', ['type' => 'leads', 'params' => [
            'keywords' => ['gym'], 'lat' => 25.08, 'lng' => 55.14, 'radius_km' => 2, 'country' => 'AE', 'sources' => ['maps'], 'profile_id' => $id,
        ]])->assertStatus(422);
    }

    public function test_search_stores_a_snapshot_of_its_profile(): void
    {
        $owner = $this->makeUser('owner');
        $id = $this->actingAs($owner)->spa()->postJson('/api/v1/profiles', $this->payload())->json('data.id');

        $searchId = $this->actingAs($owner)->spa()->postJson('/api/v1/searches', ['type' => 'leads', 'params' => [
            'keywords' => ['real estate agency'], 'lat' => 25.08, 'lng' => 55.14, 'radius_km' => 2, 'country' => 'AE',
            'sources' => ['maps', 'osm'], 'profile_id' => $id,
        ]])->assertCreated()->json('data.id');

        $search = Search::findOrFail($searchId);
        $this->assertSame($id, $search->profile_id);
        $this->assertSame(['estate agent'], $search->params['profile']['synonyms']);
        $this->assertSame(['site_issues', 'no_analytics'], $search->params['profile']['need_signals']);
        $this->assertSame(['holiday homes'], $search->params['profile']['exclusions']);
    }

    public function test_suggest_queues_a_worker_job_and_clears_old_suggestions(): void
    {
        $owner = $this->makeUser('owner');
        $p = new NicheProfile;
        $p->forceFill(['workspace_id' => $owner->current_workspace_id, 'slug' => 'gyms', 'name' => 'Gyms', 'keywords' => ['gym'],
            'suggestions' => ['rules' => ['old']]])->save();

        $this->actingAs($owner)->spa()->postJson("/api/v1/profiles/{$p->id}/suggest", ['country' => 'de'])->assertStatus(202);

        $job = \App\Models\WorkerJob::where('type', 'profile.suggest')->sole();
        $this->assertEquals(['profile_id' => $p->id, 'country' => 'DE'], $job->payload);
        $this->assertNull($p->fresh()->suggestions);
    }

    public function test_ai_status_reads_config_and_never_exposes_keys(): void
    {
        config(['services.llm.mode' => 'api', 'services.llm.gemini.key' => 'test-secret-gemini-key']);
        $res = $this->actingAs($this->makeUser('viewer'))->spa()->getJson('/api/v1/ai/status')->assertOk();
        $res->assertJsonPath('data.mode', 'api')->assertJsonPath('data.active', true)->assertJsonPath('data.providers.1.configured', true);
        $this->assertStringNotContainsString('test-secret-gemini-key', $res->getContent());
    }

    public function test_ai_status_never_exposes_keys(): void
    {
        config(['services.llm.mode' => 'off']);
        $viewer = $this->makeUser('viewer');
        $res = $this->actingAs($viewer)->spa()->getJson('/api/v1/ai/status')->assertOk();
        $res->assertJsonPath('data.mode', 'off')->assertJsonPath('data.active', false)->assertJsonCount(3, 'data.providers');
        $this->assertStringNotContainsString('_KEY', $res->getContent());
    }
}
