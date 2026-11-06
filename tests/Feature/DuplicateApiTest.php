<?php

namespace Tests\Feature;

use App\Models\MergeCandidate;
use App\Models\MergeLog;
use App\Models\Search;
use App\Models\WorkerJob;
use Illuminate\Foundation\Testing\RefreshDatabase;
use Tests\Concerns\CreatesLeads;
use Tests\Concerns\CreatesWorkspaceUsers;
use Tests\TestCase;

class DuplicateApiTest extends TestCase
{
    use CreatesLeads, CreatesWorkspaceUsers, RefreshDatabase;

    private function candidate(Search $search, array $attrs = []): MergeCandidate
    {
        $n = MergeCandidate::count();
        $a = $this->makeBusiness($search, ['name' => 'Cafe Aylanto', 'google_data_id' => '0x1:0x'.(2 * $n + 1)]);
        $b = $this->makeBusiness($search, ['name' => 'Cafe Aylanto Gulberg', 'google_data_id' => '0x1:0x'.(2 * $n + 2)]);
        $c = new MergeCandidate;
        $c->forceFill(array_merge([
            'workspace_id' => $search->workspace_id, 'search_id' => $search->id,
            'business_a_id' => min($a->id, $b->id), 'business_b_id' => max($a->id, $b->id),
            'score' => 0.79, 'status' => 'pending',
            'features' => ['dist_m' => 8.2, 'name_sim' => 0.8, 'same_phone' => false, 'same_domain' => false, 'conflict' => 'google_maps'],
        ], $attrs))->save();

        return $c;
    }

    public function test_lists_pending_pairs_with_both_businesses(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $c = $this->candidate($search);
        $this->candidate($search, ['status' => 'rejected']);

        $this->actingAs($owner)->spa()->getJson("/api/v1/searches/{$search->id}/duplicates")
            ->assertOk()
            ->assertJsonCount(1, 'data')
            ->assertJsonPath('data.0.id', $c->id)
            ->assertJsonPath('data.0.conflict', 'google_maps')
            ->assertJsonPath('data.0.distance_m', 8.2)
            ->assertJsonPath('data.0.a.name', 'Cafe Aylanto')
            ->assertJsonPath('meta.merges', []);
    }

    public function test_merge_marks_pair_merging_and_queues_one_worker_job(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $c = $this->candidate($search);

        $this->actingAs($owner)->spa()->postJson("/api/v1/duplicates/{$c->id}/merge")->assertStatus(202)->assertJsonPath('data.status', 'merging');
        $this->actingAs($owner)->spa()->postJson("/api/v1/duplicates/{$c->id}/merge")->assertStatus(409);

        $this->assertSame('merging', $c->fresh()->status);
        $job = WorkerJob::where('type', 'resolve.merge')->sole();
        $this->assertEquals(['search_id' => $search->id, 'candidate_id' => $c->id, 'user_id' => $owner->id], $job->payload);
        $this->assertSame($search->workspace_id, $job->workspace_id);
    }

    public function test_reject_records_who_decided(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $c = $this->candidate($search);

        $this->actingAs($owner)->spa()->postJson("/api/v1/duplicates/{$c->id}/reject")->assertOk();

        $c->refresh();
        $this->assertSame('rejected', $c->status);
        $this->assertSame($owner->id, $c->decided_by);
        $this->assertSame(0, WorkerJob::where('type', 'resolve.merge')->count());
    }

    public function test_undo_queues_unmerge_once_and_refuses_undone_merges(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $survivor = $this->makeBusiness($search, ['name' => 'Salt n Pepper']);
        $log = new MergeLog;
        $log->forceFill(['workspace_id' => $search->workspace_id, 'survivor_id' => $survivor->id, 'merged_business_id' => 999,
            'search_id' => $search->id, 'mode' => 'auto', 'score' => 0.95, 'snapshot' => ['merged' => ['name' => 'Salt n Pepper Village']]])->save();

        $this->actingAs($owner)->spa()->getJson("/api/v1/searches/{$search->id}/duplicates")
            ->assertJsonPath('meta.merges.0.merged_name', 'Salt n Pepper Village')
            ->assertJsonPath('meta.merges.0.survivor.name', 'Salt n Pepper');
        $this->actingAs($owner)->spa()->postJson("/api/v1/merges/{$log->id}/undo")->assertStatus(202);
        $this->actingAs($owner)->spa()->postJson("/api/v1/merges/{$log->id}/undo")->assertStatus(202);
        $this->assertSame(1, WorkerJob::where('type', 'resolve.unmerge')->count());
        $this->actingAs($owner)->spa()->getJson("/api/v1/searches/{$search->id}/duplicates")->assertJsonPath('meta.merges.0.undoing', true);

        $log->forceFill(['undone_at' => now()])->save();
        $this->actingAs($owner)->spa()->postJson("/api/v1/merges/{$log->id}/undo")->assertStatus(409);
    }

    public function test_viewer_can_list_but_not_decide(): void
    {
        $owner = $this->makeUser('owner');
        $viewer = $this->makeUser('viewer', \App\Models\Workspace::find($owner->current_workspace_id));
        $search = $this->leadsSearchFor($owner);
        $c = $this->candidate($search);

        $this->actingAs($viewer)->spa()->getJson("/api/v1/searches/{$search->id}/duplicates")->assertOk();
        $this->actingAs($viewer)->spa()->postJson("/api/v1/duplicates/{$c->id}/merge")->assertForbidden();
        $this->actingAs($viewer)->spa()->postJson("/api/v1/duplicates/{$c->id}/reject")->assertForbidden();
    }

    public function test_other_workspace_gets_404(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $c = $this->candidate($search);
        $intruder = $this->makeUser('owner');

        $this->actingAs($intruder)->spa()->getJson("/api/v1/searches/{$search->id}/duplicates")->assertNotFound();
        $this->actingAs($intruder)->spa()->postJson("/api/v1/duplicates/{$c->id}/merge")->assertNotFound();
        $this->actingAs($intruder)->spa()->postJson("/api/v1/duplicates/{$c->id}/reject")->assertNotFound();
        $this->assertSame('pending', $c->fresh()->status);
    }
}
