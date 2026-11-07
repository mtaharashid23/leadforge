<?php

namespace Tests\Feature;

use App\Models\Business;
use App\Models\SuppressionEntry;
use Illuminate\Foundation\Testing\RefreshDatabase;
use Tests\Concerns\CreatesLeads;
use Tests\Concerns\CreatesWorkspaceUsers;
use Illuminate\Support\Facades\DB;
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

    public function test_signals_are_listed_with_evidence_and_filterable(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $hiring = $this->makeBusiness($search, ['name' => 'Hiring Co', 'score' => 70]);
        $quiet = $this->makeBusiness($search, ['name' => 'Quiet Co', 'score' => 90]);
        DB::table('business_signals')->insert([
            ['workspace_id' => $search->workspace_id, 'business_id' => $hiring->id, 'kind' => 'hiring', 'source' => 'site',
                'evidence_key' => 'k1', 'observed_at' => now()->subDays(3), 'evidence_url' => 'https://hiring.pk/careers',
                'summary' => 'Hiring: machine operator', 'data' => '{"title":"Machine operator"}'],
            ['workspace_id' => $search->workspace_id, 'business_id' => $hiring->id, 'kind' => 'new_domain', 'source' => 'rdap',
                'evidence_key' => 'hiring.pk', 'observed_at' => null, 'evidence_url' => null, 'summary' => 'Domain registered recently', 'data' => '{}'],
        ]);
        $api = $this->actingAs($owner)->spa();

        $api->getJson("/api/v1/searches/{$search->id}/leads?signal=hiring")->assertOk()
            ->assertJsonCount(1, 'data')->assertJsonPath('data.0.name', 'Hiring Co')->assertJsonPath('data.0.signal_kinds', ['hiring', 'new_domain']);
        $api->getJson("/api/v1/searches/{$search->id}/leads?signal=any")->assertOk()->assertJsonCount(1, 'data');
        $api->getJson("/api/v1/searches/{$search->id}/leads?signal=bogus")->assertStatus(422);
        $api->getJson("/api/v1/searches/{$search->id}/leads")->assertJsonPath('data.0.name', 'Quiet Co')->assertJsonPath('data.0.signal_kinds', []);

        $show = $api->getJson("/api/v1/leads/{$hiring->id}")->assertOk();
        $show->assertJsonPath('data.signals.0.kind', 'hiring')->assertJsonPath('data.signals.0.evidence_url', 'https://hiring.pk/careers')
            ->assertJsonPath('data.signals.1.observed_at', null);
        $this->assertSame($quiet->id, $quiet->id);
    }

    public function test_show_includes_the_matched_company_registry_entry_only(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $matched = $this->makeBusiness($search, ['name' => 'Bloom Ltd']);
        $unmatched = $this->makeBusiness($search, ['name' => 'Rose Co']);
        DB::table('business_registrations')->insert([
            ['workspace_id' => $search->workspace_id, 'business_id' => $matched->id, 'registry' => 'companies_house', 'outcome' => 'matched',
                'company_number' => '12345678', 'legal_name' => 'BLOOM LTD', 'company_status' => 'active', 'incorporated_on' => '2026-09-28',
                'sic_codes' => json_encode([['code' => '47760', 'label' => 'Retail sale of flowers']]), 'match_reason' => 'same postcode',
                'source_url' => 'https://find-and-update.company-information.service.gov.uk/company/12345678', 'fetched_at' => now()],
            ['workspace_id' => $search->workspace_id, 'business_id' => $unmatched->id, 'registry' => 'companies_house', 'outcome' => 'no_match',
                'company_number' => null, 'legal_name' => null, 'company_status' => null, 'incorporated_on' => null, 'sic_codes' => '[]',
                'match_reason' => null, 'source_url' => null, 'fetched_at' => now()],
        ]);
        $api = $this->actingAs($owner)->spa();

        $api->getJson("/api/v1/leads/{$matched->id}")->assertOk()
            ->assertJsonPath('data.registration.company_number', '12345678')->assertJsonPath('data.registration.incorporated_on', '2026-09-28')
            ->assertJsonPath('data.registration.sic_codes.0.code', '47760');
        $api->getJson("/api/v1/leads/{$unmatched->id}")->assertOk()->assertJsonPath('data.registration', null);
        DB::table('business_registrations')->where('business_id', $unmatched->id)->update(['outcome' => 'dissolved', 'company_number' => '87654321',
            'company_status' => 'dissolved', 'ceased_on' => '2021-02-09']);
        $api->getJson("/api/v1/leads/{$unmatched->id}")->assertJsonPath('data.registration.outcome', 'dissolved')
            ->assertJsonPath('data.registration.ceased_on', '2021-02-09');
        $this->assertArrayNotHasKey('registration', $api->getJson("/api/v1/searches/{$search->id}/leads")->json('data.0'));
    }

    public function test_text_search_also_matches_the_category(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $this->makeBusiness($search, ['name' => 'GM Chowdri and Sons', 'primary_category' => 'Uniform store', 'categories' => ['Uniform store']]);
        $this->makeBusiness($search, ['name' => 'Colour Wave', 'primary_category' => 'Screen printing shop', 'categories' => ['Screen printing shop']]);

        $this->actingAs($owner)->spa()->getJson("/api/v1/searches/{$search->id}/leads?q=uniform")->assertOk()
            ->assertJsonCount(1, 'data')->assertJsonPath('data.0.name', 'GM Chowdri and Sons');
    }

    public function test_platform_filter_finds_shopify_stores(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $this->makeBusiness($search, ['name' => 'Shop Co', 'tech' => [['name' => 'Shopify', 'category' => 'ecommerce']]]);
        $this->makeBusiness($search, ['name' => 'WP Co', 'tech' => [['name' => 'WordPress', 'category' => 'cms']]]);
        $api = $this->actingAs($owner)->spa();

        $api->getJson("/api/v1/searches/{$search->id}/leads?platform=shopify")->assertOk()->assertJsonCount(1, 'data')->assertJsonPath('data.0.name', 'Shop Co');
        $api->getJson("/api/v1/searches/{$search->id}/leads?platform=wordpress")->assertJsonPath('data.0.name', 'WP Co');
        $api->getJson("/api/v1/searches/{$search->id}/leads?platform=drupal")->assertStatus(422);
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

    public function test_verdict_and_tier_filters_and_fields(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $good = $this->makeBusiness($search, ['score' => 82, 'tier' => 'strong', 'score_confidence' => 0.8, 'email' => 'hi@g.pk',
            'email_verdict' => 'likely_valid', 'phone_e164' => '+923001234567', 'phone_verdict' => 'verified',
            'tech' => [['name' => 'WordPress', 'category' => 'cms']], 'site_audit' => ['issues' => ['no_viewport']]],
            [['email', 'hi@g.pk', ['verdict' => 'likely_valid', 'confidence' => 0.8, 'verify_detail' => ['reason' => 'published_own_domain']]]]);
        $this->makeBusiness($search, ['score' => 30, 'tier' => 'low', 'email_verdict' => 'invalid'],
            [['email', 'x@gone.pk', ['verdict' => 'invalid']], ['email', 'info@gone.pk', ['origin' => 'guessed', 'verdict' => 'risky']]]);
        $base = "/api/v1/searches/{$search->id}/leads";

        $this->actingAs($owner)->spa()->getJson("{$base}?has_email=1")->assertJsonCount(1, 'data')->assertJsonPath('data.0.id', $good->id);
        $this->actingAs($owner)->spa()->getJson("{$base}?deliverable_email=1")->assertJsonCount(1, 'data');
        $this->actingAs($owner)->spa()->getJson("{$base}?verified_phone=1")->assertJsonCount(1, 'data');
        $this->actingAs($owner)->spa()->getJson("{$base}?tier[]=strong&tier[]=promising")->assertJsonCount(1, 'data')
            ->assertJsonPath('data.0.tier', 'strong')->assertJsonPath('data.0.email_verdict', 'likely_valid');
        $this->actingAs($owner)->spa()->getJson("{$base}?tier[]=bogus")->assertStatus(422);

        $this->actingAs($owner)->spa()->getJson("/api/v1/leads/{$good->id}")->assertOk()
            ->assertJsonPath('data.tech.0.name', 'WordPress')
            ->assertJsonPath('data.site_audit.issues.0', 'no_viewport')
            ->assertJsonPath('data.score_confidence', 0.8)
            ->assertJsonPath('data.contacts.0.verdict', 'likely_valid')
            ->assertJsonPath('data.contacts.0.verdict_reason', 'published_own_domain');
    }

    public function test_full_details_queues_one_job_per_google_lead_per_hour(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $google = $this->makeBusiness($search, ['google_data_id' => '0x5:0x1', 'google_place_id' => 'ChIJ'.str_repeat('a', 23)]);
        $osmOnly = $this->makeBusiness($search, ['osm_id' => 'node/5']);

        $this->actingAs($owner)->spa()->postJson('/api/v1/leads/full-details', ['ids' => [$google->id, $osmOnly->id]])
            ->assertStatus(202)->assertJsonPath('data.queued', 1)->assertJsonPath('data.skipped', 1);
        $this->actingAs($owner)->spa()->postJson('/api/v1/leads/full-details', ['ids' => [$google->id]])
            ->assertStatus(202)->assertJsonPath('data.queued', 0);

        $job = \App\Models\WorkerJob::where('type', 'maps.place')->sole();
        $this->assertEquals(['search_id' => $search->id, 'business_id' => $google->id], $job->payload);
        $this->actingAs($owner)->spa()->postJson('/api/v1/leads/full-details', ['ids' => []])->assertStatus(422);
        $this->actingAs($owner)->spa()->getJson("/api/v1/leads/{$google->id}")->assertJsonPath('data.has_google_listing', true);
    }

    public function test_full_details_is_forbidden_for_viewers(): void
    {
        $owner = $this->makeUser('owner');
        $lead = $this->makeBusiness($this->leadsSearchFor($owner), ['google_data_id' => '0x5:0x2', 'google_place_id' => 'ChIJ'.str_repeat('b', 23)]);
        $viewer = $this->makeUser('viewer', \App\Models\Workspace::find($owner->current_workspace_id));

        $this->actingAs($viewer)->spa()->postJson('/api/v1/leads/full-details', ['ids' => [$lead->id]])->assertForbidden();
        $this->assertSame(0, \App\Models\WorkerJob::where('type', 'maps.place')->count());
    }

    public function test_full_details_never_queues_another_workspaces_leads(): void
    {
        $lead = $this->makeBusiness($this->leadsSearchFor($this->makeUser('owner')), ['google_data_id' => '0x5:0x3', 'google_place_id' => 'ChIJ'.str_repeat('c', 23)]);

        $this->actingAs($this->makeUser('owner'))->spa()->postJson('/api/v1/leads/full-details', ['ids' => [$lead->id]])
            ->assertStatus(202)->assertJsonPath('data.queued', 0);
        $this->assertSame(0, \App\Models\WorkerJob::where('type', 'maps.place')->count());
    }

    public function test_template_opener_uses_real_facts_and_ai_needs_a_provider(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $search->forceFill(['params' => [...$search->params, 'profile' => ['id' => 1, 'name' => 'Web', 'offer' => 'Website design and redesign']]])->save();
        $noSite = $this->makeBusiness($search, ['name' => 'Rehan Dental | Root Canal Expert', 'rating' => 4.7, 'website' => null, 'enrich_note' => 'no website']);
        $oldSite = $this->makeBusiness($search, ['name' => 'Smile Studio', 'website' => 'https://smile.pk',
            'site_audit' => ['issues' => ['no_viewport', 'slow']], 'tech' => []]);

        $a = $this->actingAs($owner)->spa()->postJson("/api/v1/leads/{$noSite->id}/icebreaker", ['mode' => 'template'])->assertOk()->json('data.text');
        $b = $this->actingAs($owner)->spa()->postJson("/api/v1/leads/{$oldSite->id}/icebreaker", ['mode' => 'template'])->assertOk()->json('data.text');

        $this->assertStringContainsString('Hi Rehan Dental team', $a);
        $this->assertStringContainsString("couldn't find a website", $a);
        $this->assertStringContainsString('website design and redesign', $a);
        $this->assertStringContainsString("isn't easy to use on a phone", $b);
        $this->assertSame('template', $noSite->fresh()->icebreaker['source']);
        config(['services.llm.mode' => 'off']);
        $this->actingAs($owner)->spa()->postJson("/api/v1/leads/{$noSite->id}/icebreaker", ['mode' => 'ai'])->assertStatus(422);
        config(['services.llm.mode' => 'api', 'services.llm.gemini.key' => 'k']);
        $this->actingAs($owner)->spa()->postJson("/api/v1/leads/{$noSite->id}/icebreaker", ['mode' => 'ai'])->assertStatus(202);
        $this->assertSame(1, \App\Models\WorkerJob::where('type', 'ai.icebreaker')->count());
    }
}
