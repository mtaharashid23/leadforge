<?php

namespace Tests\Feature;

use App\Models\Business;
use App\Models\SuppressionEntry;
use Illuminate\Foundation\Testing\RefreshDatabase;
use Tests\Concerns\CreatesLeads;
use Tests\Concerns\CreatesWorkspaceUsers;
use Tests\TestCase;

class LeadApiTest extends TestCase
{
    use CreatesLeads, CreatesWorkspaceUsers, RefreshDatabase;

    public function test_index_filters_and_sorts(): void
    {
        $user = $this->makeUser('viewer');
        $search = $this->leadsSearchFor($this->makeUser('owner', \App\Models\Workspace::find($user->current_workspace_id)));
        $withEmail = $this->makeBusiness($search, ['score' => 80, 'email' => 'info@a.pk', 'website' => 'https://a.pk', 'domain' => 'a.pk', 'rating' => 4.6], [['email', 'info@a.pk']]);
        $phoneOnly = $this->makeBusiness($search, ['score' => 40, 'phone_e164' => '+923001234567', 'rating' => 3.9], [['phone', '+923001234567']]);

        $all = $this->actingAs($user)->spa()->getJson("/api/v1/searches/{$search->id}/leads?sort=-score")->assertOk();
        $this->assertSame([$withEmail->id, $phoneOnly->id], array_column($all->json('data'), 'id'));

        $this->actingAs($user)->spa()->getJson("/api/v1/searches/{$search->id}/leads?has_email=1")
            ->assertJsonCount(1, 'data')->assertJsonPath('data.0.id', $withEmail->id);
        $this->actingAs($user)->spa()->getJson("/api/v1/searches/{$search->id}/leads?has_phone=1")
            ->assertJsonCount(1, 'data')->assertJsonPath('data.0.id', $phoneOnly->id);
        $this->actingAs($user)->spa()->getJson("/api/v1/searches/{$search->id}/leads?min_rating=4.5")
            ->assertJsonCount(1, 'data');
        $this->actingAs($user)->spa()->getJson("/api/v1/searches/{$search->id}/leads?sort=bogus")->assertStatus(422);
    }

    public function test_leads_are_tenant_scoped(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $lead = $this->makeBusiness($search);
        $intruder = $this->makeUser('owner');

        $this->actingAs($intruder)->spa()->getJson("/api/v1/searches/{$search->id}/leads")->assertNotFound();
        $this->actingAs($intruder)->spa()->getJson("/api/v1/leads/{$lead->id}")->assertNotFound();
        $this->actingAs($intruder)->spa()->patchJson("/api/v1/leads/{$lead->id}", ['status' => 'won'])->assertNotFound();
    }

    public function test_show_includes_contacts_sources_and_provenance(): void
    {
        $owner = $this->makeUser('owner');
        $lead = $this->makeBusiness($this->leadsSearchFor($owner), [], [['email', 'hello@b.pk'], ['whatsapp', '+923001112223']]);

        $this->actingAs($owner)->spa()->getJson("/api/v1/leads/{$lead->id}")
            ->assertOk()
            ->assertJsonPath('data.contacts.0.kind', 'email')
            ->assertJsonPath('data.provenance.name.source', 'google_maps');
    }

    public function test_viewer_cannot_update_status(): void
    {
        $ws = $this->makeUser('owner');
        $lead = $this->makeBusiness($this->leadsSearchFor($ws));
        $viewer = $this->makeUser('viewer', \App\Models\Workspace::find($ws->current_workspace_id));

        $this->actingAs($viewer)->spa()->patchJson("/api/v1/leads/{$lead->id}", ['status' => 'contacted'])->assertForbidden();
    }

    public function test_owner_updates_status_and_invalid_status_is_422(): void
    {
        $ws = $this->makeUser('owner');
        $lead = $this->makeBusiness($this->leadsSearchFor($ws));

        $this->actingAs($ws)->spa()->patchJson("/api/v1/leads/{$lead->id}", ['status' => 'contacted'])
            ->assertOk()->assertJsonPath('data.status', 'contacted');
        $this->actingAs($ws)->spa()->patchJson("/api/v1/leads/{$lead->id}", ['status' => 'suppressed'])->assertStatus(422);
        $this->actingAs($ws)->spa()->patchJson("/api/v1/leads/{$lead->id}", ['status' => 'nope'])->assertStatus(422);
    }

    public function test_delete_removes_lead_and_suppresses_identifiers(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $lead = $this->makeBusiness($search, ['domain' => 'gone.pk', 'email' => 'x@gone.pk', 'phone_e164' => '+923009998887']);

        $this->actingAs($owner)->spa()->deleteJson("/api/v1/leads/{$lead->id}")->assertNoContent();

        $this->assertNull(Business::find($lead->id));
        $this->assertSame(3, SuppressionEntry::where('workspace_id', $owner->current_workspace_id)->count());
    }

    public function test_suppressed_leads_hidden_by_default(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $keep = $this->makeBusiness($search, ['domain' => 'keep.pk']);
        $hide = $this->makeBusiness($search, ['domain' => 'hide.pk']);

        $this->actingAs($owner)->spa()->postJson("/api/v1/leads/{$hide->id}/suppress", ['reason' => 'asked us to stop'])->assertOk();

        $this->actingAs($owner)->spa()->getJson("/api/v1/searches/{$search->id}/leads")
            ->assertJsonCount(1, 'data')->assertJsonPath('data.0.id', $keep->id);
        $this->actingAs($owner)->spa()->getJson("/api/v1/searches/{$search->id}/leads?include_suppressed=1")
            ->assertJsonCount(2, 'data');
    }

    public function test_suppression_by_identifier_applies_to_other_leads_with_same_domain(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $a = $this->makeBusiness($search, ['domain' => 'chain.pk']);
        $this->makeBusiness($search, ['domain' => 'chain.pk']);

        $this->actingAs($owner)->spa()->postJson("/api/v1/leads/{$a->id}/suppress")->assertOk();

        $this->actingAs($owner)->spa()->getJson("/api/v1/searches/{$search->id}/leads")->assertJsonCount(0, 'data');
    }
}
