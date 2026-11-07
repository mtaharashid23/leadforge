<?php

namespace Tests\Feature;

use App\Models\WorkerJob;
use Illuminate\Foundation\Testing\RefreshDatabase;
use Illuminate\Support\Facades\DB;
use Tests\Concerns\CreatesLeads;
use Tests\Concerns\CreatesWorkspaceUsers;
use Tests\TestCase;

class FeedbackApiTest extends TestCase
{
    use CreatesLeads, CreatesWorkspaceUsers, RefreshDatabase;

    public function test_label_upserts_and_queues_one_relearn_per_window(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $a = $this->makeBusiness($search, ['tier' => 'strong']);
        $b = $this->makeBusiness($search, ['tier' => 'low']);

        $this->actingAs($owner)->spa()->putJson("/api/v1/leads/{$a->id}/feedback", ['label' => 'reject', 'reasons' => ['wrong_industry']])
            ->assertOk()->assertJsonPath('data.label', 'reject');
        $this->actingAs($owner)->spa()->putJson("/api/v1/leads/{$a->id}/feedback", ['label' => 'keep'])->assertOk();
        $this->actingAs($owner)->spa()->putJson("/api/v1/leads/{$b->id}/feedback", ['label' => 'reject'])->assertOk();

        $this->assertSame(2, DB::table('lead_feedback')->count());
        $this->assertSame('keep', DB::table('lead_feedback')->where('business_id', $a->id)->value('label'));
        $this->assertSame($search->id, DB::table('lead_feedback')->where('business_id', $a->id)->value('search_id'));
        $this->assertLessThanOrEqual(2, WorkerJob::where('type', 'feedback.learn')->count()); // one per 30 s window
        $this->assertGreaterThanOrEqual(1, WorkerJob::where('type', 'feedback.learn')->count());

        $this->actingAs($owner)->spa()->getJson("/api/v1/leads/{$a->id}")->assertJsonPath('data.feedback.label', 'keep');
        $summary = $this->actingAs($owner)->spa()->getJson("/api/v1/feedback/summary?search_id={$search->id}")->assertOk();
        $summary->assertJsonPath('data.counts', ['keep' => 1, 'maybe' => 0, 'reject' => 1]);
        $tiers = collect($summary->json('data.tiers'))->keyBy('tier');
        $this->assertSame(1, (int) $tiers['strong']['keep']);
        $this->assertSame(1, (int) $tiers['low']['reject']);
    }

    public function test_validation_delete_and_permissions(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $lead = $this->makeBusiness($search);

        $this->actingAs($owner)->spa()->putJson("/api/v1/leads/{$lead->id}/feedback", ['label' => 'love'])->assertStatus(422);
        $this->actingAs($owner)->spa()->putJson("/api/v1/leads/{$lead->id}/feedback", ['label' => 'reject', 'reasons' => ['vibes']])->assertStatus(422);
        $this->actingAs($owner)->spa()->putJson("/api/v1/leads/{$lead->id}/feedback", ['label' => 'maybe'])->assertOk();
        $this->actingAs($owner)->spa()->deleteJson("/api/v1/leads/{$lead->id}/feedback")->assertNoContent();
        $this->assertSame(0, DB::table('lead_feedback')->count());
    }

    public function test_summary_says_when_labels_cannot_be_learned_from_yet(): void
    {
        $owner = $this->makeUser('owner');
        $ws = $owner->currentWorkspaceId();
        DB::table('feedback_models')->insert(['workspace_id' => $ws, 'profile_id' => 0, 'labels' => 9, 'weights' => '{}',
            'changes' => '[]', 'suggested_exclusions' => '[]', 'updated_at' => now()]);

        $this->actingAs($owner)->spa()->getJson('/api/v1/feedback/summary')->assertOk()
            ->assertJsonPath('data.model.active', false)->assertJsonPath('data.model.needs_contrast', true);

        DB::table('feedback_models')->where('workspace_id', $ws)->update(['weights' => '{"cat:x": 0.4}']);
        $this->actingAs($owner)->spa()->getJson('/api/v1/feedback/summary')->assertOk()
            ->assertJsonPath('data.model.active', true)->assertJsonPath('data.model.needs_contrast', false);
    }

    public function test_viewer_cannot_label(): void
    {
        $owner = $this->makeUser('owner');
        $lead = $this->makeBusiness($this->leadsSearchFor($owner));
        $viewer = $this->makeUser('viewer', \App\Models\Workspace::find($owner->current_workspace_id));

        $this->actingAs($viewer)->spa()->putJson("/api/v1/leads/{$lead->id}/feedback", ['label' => 'keep'])->assertForbidden();
    }

    public function test_other_workspace_cannot_label(): void
    {
        $lead = $this->makeBusiness($this->leadsSearchFor($this->makeUser('owner')));

        $this->actingAs($this->makeUser('owner'))->spa()->putJson("/api/v1/leads/{$lead->id}/feedback", ['label' => 'keep'])->assertNotFound();
    }
}
