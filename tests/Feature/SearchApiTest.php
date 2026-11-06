<?php

namespace Tests\Feature;

use App\Models\Search;
use App\Models\WorkerJob;
use Illuminate\Foundation\Testing\RefreshDatabase;
use Tests\Concerns\CreatesWorkspaceUsers;
use Tests\TestCase;

class SearchApiTest extends TestCase
{
    use CreatesWorkspaceUsers, RefreshDatabase;

    public function test_create_search_inserts_search_and_worker_job_atomically(): void
    {
        $user = $this->makeUser('member');
        $other = \App\Models\Workspace::create(['name' => 'Other']);

        $res = $this->actingAs($user)->spa()->postJson('/api/v1/searches', [
            'type' => 'demo',
            'params' => ['steps' => 7, 'step_seconds' => 0.5],
            'workspace_id' => $other->id, // must be ignored
        ]);

        $res->assertCreated()->assertJsonPath('data.status', 'queued');
        $search = Search::findOrFail($res->json('data.id'));
        $this->assertSame($user->current_workspace_id, $search->workspace_id);

        $job = WorkerJob::where('search_id', $search->id)->sole();
        $this->assertSame('demo.count', $job->type);
        $this->assertSame('queued', $job->status);
        $this->assertSame($search->workspace_id, $job->workspace_id);
        $this->assertEquals(['search_id' => $search->id, 'steps' => 7, 'step_seconds' => 0.5], $job->payload);
    }

    public function test_steps_over_100_is_422(): void
    {
        $user = $this->makeUser('member');

        $this->actingAs($user)->spa()->postJson('/api/v1/searches', ['type' => 'demo', 'params' => ['steps' => 101]])
            ->assertStatus(422)->assertJsonValidationErrors('params.steps');
        $this->assertSame(0, WorkerJob::count());
    }

    public function test_viewer_cannot_create_search_403(): void
    {
        $viewer = $this->makeUser('viewer');

        $this->actingAs($viewer)->spa()->postJson('/api/v1/searches', ['type' => 'demo', 'params' => ['steps' => 3]])
            ->assertForbidden();
    }

    public function test_cross_workspace_search_is_not_found(): void
    {
        $owner = $this->makeUser('owner');
        $intruder = $this->makeUser('owner');
        $search = $this->createSearchFor($owner);

        $this->actingAs($intruder)->spa()->getJson("/api/v1/searches/{$search->id}")->assertNotFound();
        $this->actingAs($intruder)->spa()->get("/api/v1/searches/{$search->id}/stream")->assertNotFound();
    }

    public function test_index_lists_only_current_workspace(): void
    {
        $a = $this->makeUser('owner');
        $b = $this->makeUser('owner');
        $mine = $this->createSearchFor($a);
        $this->createSearchFor($b);

        $res = $this->actingAs($a)->spa()->getJson('/api/v1/searches')->assertOk();

        $this->assertSame([$mine->id], array_column($res->json('data'), 'id'));
    }

    public function test_index_includes_status_counts_for_current_workspace(): void
    {
        $a = $this->makeUser('owner');
        $b = $this->makeUser('owner');
        $this->createSearchFor($a);
        $this->createSearchFor($a)->forceFill(['status' => 'done'])->save();
        $this->createSearchFor($b)->forceFill(['status' => 'failed'])->save();

        $res = $this->actingAs($a)->spa()->getJson('/api/v1/searches')->assertOk();

        $res->assertJsonPath('meta.stats', ['total' => 2, 'queued' => 1, 'running' => 0, 'done' => 1, 'failed' => 0, 'cancelled' => 0]);
    }

    public function test_stream_sends_snapshot_and_retry(): void
    {
        $user = $this->makeUser('viewer');
        $search = $this->createSearchFor($user);
        $search->forceFill(['status' => 'done', 'progress' => ['done' => 3, 'total' => 3, 'message' => null]])->save();

        $res = $this->actingAs($user)->spa()->get("/api/v1/searches/{$search->id}/stream");

        $res->assertOk();
        $this->assertStringStartsWith('text/event-stream', $res->headers->get('Content-Type'));
        $body = $res->streamedContent();
        $this->assertStringContainsString('retry: 2000', $body);
        $this->assertStringContainsString('event: progress', $body);
        $this->assertStringContainsString('"status":"done"', $body);
    }

    public function test_delete_search_removes_jobs_and_leads_only_this_search_found(): void
    {
        $owner = $this->makeUser('owner');
        $a = app(\App\Actions\CreateSearch::class)->handle($owner, 'leads', ['keywords' => ['dentist'], 'lat' => 24.86, 'lng' => 67.01, 'radius_km' => 1, 'country' => 'PK', 'sources' => ['maps']]);
        $b = app(\App\Actions\CreateSearch::class)->handle($owner, 'leads', ['keywords' => ['clinic'], 'lat' => 24.86, 'lng' => 67.01, 'radius_km' => 1, 'country' => 'PK', 'sources' => ['maps']]);
        $only = $this->bizIn([$a]);
        $shared = $this->bizIn([$a, $b]);

        $this->actingAs($owner)->spa()->deleteJson("/api/v1/searches/{$a->id}")->assertNoContent();

        $this->assertNull(Search::find($a->id));
        $this->assertSame(0, WorkerJob::where('search_id', $a->id)->count());
        $this->assertNull(\App\Models\Business::find($only));
        $this->assertNotNull(\App\Models\Business::find($shared));
    }

    public function test_delete_search_requires_permission_and_workspace(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->createSearchFor($owner);
        $member = $this->makeUser('member', \App\Models\Workspace::find($owner->current_workspace_id));

        $this->actingAs($member)->spa()->deleteJson("/api/v1/searches/{$search->id}")->assertForbidden();
        $this->assertNotNull(Search::find($search->id));
    }

    public function test_delete_search_in_other_workspace_is_404(): void
    {
        $search = $this->createSearchFor($this->makeUser('owner'));
        $this->actingAs($this->makeUser('owner'))->spa()->deleteJson("/api/v1/searches/{$search->id}")->assertNotFound();
    }

    /** @param list<Search> $searches */
    private function bizIn(array $searches): int
    {
        $id = \Illuminate\Support\Facades\DB::table('businesses')->insertGetId([
            'workspace_id' => $searches[0]->workspace_id, 'stable_id' => 'b_'.substr(md5(uniqid()), 0, 14),
            'name' => 'X', 'name_norm' => 'x', 'created_at' => now(), 'updated_at' => now(),
        ]);
        foreach ($searches as $s) {
            \Illuminate\Support\Facades\DB::table('search_business')->insert(['search_id' => $s->id, 'business_id' => $id]);
        }

        return $id;
    }

    private function createSearchFor($user): Search
    {
        return app(\App\Actions\CreateSearch::class)->handle($user, 'demo', ['steps' => 3]);
    }
}
