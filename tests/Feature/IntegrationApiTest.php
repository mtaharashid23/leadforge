<?php

namespace Tests\Feature;

use App\Models\Integration;
use Illuminate\Foundation\Testing\RefreshDatabase;
use Illuminate\Http\Client\Request as HttpRequest;
use Illuminate\Support\Facades\Http;
use Tests\Concerns\CreatesLeads;
use Tests\Concerns\CreatesWorkspaceUsers;
use Tests\TestCase;

class IntegrationApiTest extends TestCase
{
    use CreatesLeads, CreatesWorkspaceUsers, RefreshDatabase;

    private function integration($owner, string $kind, array $config): Integration
    {
        $i = new Integration;
        $i->forceFill(['workspace_id' => $owner->current_workspace_id, 'kind' => $kind, 'name' => $kind, 'config' => $config])->save();

        return $i;
    }

    public function test_secrets_are_encrypted_and_never_returned(): void
    {
        $owner = $this->makeUser('owner');
        $res = $this->actingAs($owner)->spa()->postJson('/api/v1/integrations', ['kind' => 'hubspot', 'name' => 'CRM', 'config' => ['token' => 'pat-na1-secret-1234']])
            ->assertCreated()->assertJsonPath('data.target', 'key …1234');

        $this->assertStringNotContainsString('pat-na1-secret', $res->getContent());
        $this->assertStringNotContainsString('pat-na1-secret', \DB::table('integrations')->value('config')); // encrypted at rest
        $this->actingAs($owner)->spa()->getJson('/api/v1/integrations')->assertOk()->assertDontSee('pat-na1-secret');
    }

    public function test_webhook_must_be_public_https(): void
    {
        $owner = $this->makeUser('owner');
        foreach (['http://example.com/hook', 'https://127.0.0.1/hook', 'https://localhost/hook'] as $url) {
            $this->actingAs($owner)->spa()->postJson('/api/v1/integrations', ['kind' => 'webhook', 'name' => 'n8n', 'config' => ['url' => $url]])
                ->assertStatus(422)->assertJsonValidationErrors('config.url');
        }
    }

    public function test_push_sends_signed_chunks_without_suppressed_contacts(): void
    {
        Http::fake(['example.com/*' => Http::response(['ok' => true])]);
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $this->makeBusiness($search, ['name' => 'Keep Me', 'email' => 'hi@keep.pk', 'email_verdict' => 'likely_valid'], [['email', 'hi@keep.pk']]);
        $gone = $this->makeBusiness($search, ['name' => 'Other', 'email' => 'x@gone.pk', 'domain' => 'gone.pk'], [['email', 'x@gone.pk']]);
        $this->actingAs($owner)->spa()->postJson("/api/v1/leads/{$gone->id}/suppress")->assertOk();
        $i = $this->integration($owner, 'webhook', ['url' => 'https://example.com/hook', 'secret' => 's3cret']);

        $this->actingAs($owner)->spa()->postJson("/api/v1/searches/{$search->id}/push", ['integration_id' => $i->id])
            ->assertOk()->assertJsonPath('data.sent', 1);

        Http::assertSent(function (HttpRequest $r) {
            $body = $r->body();

            return $r->url() === 'https://example.com/hook'
                && $r->header('X-LeadForge-Signature')[0] === 'sha256='.hash_hmac('sha256', $body, 's3cret')
                && $r['leads'][0]['email'] === 'hi@keep.pk' && count($r['leads']) === 1 && ! str_contains($body, 'gone.pk');
        });
        $this->assertSame('Sent 1 leads', $i->fresh()->last_result);
    }

    public function test_google_sheet_answer_is_read_not_just_the_status(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $this->makeBusiness($search, ['name' => 'Sheet Co']);
        $url = 'https://script.google.com/macros/s/abc/exec?key=k';
        $i = $this->integration($owner, 'sheets', ['url' => $url]);
        $push = fn (int $status) => $this->actingAs($owner)->spa()->postJson("/api/v1/searches/{$search->id}/push", ['integration_id' => $i->id])->assertStatus($status);

        Http::fakeSequence('script.google.com/*')
            ->push(['ok' => false, 'error' => 'bad key'])          // Apps Script says no with HTTP 200
            ->push('<html><title>Access denied</title></html>', 403) // deployment not shared with "Anyone"
            ->push(['ok' => true, 'added' => 1]);

        $push(502)->assertJsonPath('data.sent', 0)->assertJsonPath('data.message', fn ($m) => str_contains($m, 'SHARED_KEY'));
        $push(502)->assertJsonPath('data.sent', 0)->assertJsonPath('data.message', fn ($m) => str_contains($m, 'Anyone'));
        $push(200)->assertJsonPath('data.sent', 1)->assertJsonPath('data.message', 'Sent 1 leads, 1 new rows');
    }

    public function test_hubspot_batch_and_instantly_deliverable_only(): void
    {
        Http::fake(['api.hubapi.com/*' => Http::response(['status' => 'COMPLETE']), 'api.instantly.ai/*' => Http::response(['id' => 'x'])]);
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $this->makeBusiness($search, ['name' => 'Good', 'domain' => 'good.pk', 'email' => 'a@good.pk', 'email_verdict' => 'likely_valid']);
        $this->makeBusiness($search, ['name' => 'Risky', 'email' => 'info@risky.pk', 'email_verdict' => 'risky']);
        $hub = $this->integration($owner, 'hubspot', ['token' => 't']);
        $ins = $this->integration($owner, 'instantly', ['api_key' => 'k', 'campaign_id' => 'camp-1']);

        $this->actingAs($owner)->spa()->postJson("/api/v1/searches/{$search->id}/push", ['integration_id' => $hub->id])->assertJsonPath('data.sent', 2);
        $this->actingAs($owner)->spa()->postJson("/api/v1/searches/{$search->id}/push", ['integration_id' => $ins->id])->assertJsonPath('data.sent', 1);

        Http::assertSent(fn (HttpRequest $r) => str_contains($r->url(), 'companies/batch/create') && count($r['inputs']) === 2
            && $r['inputs'][0]['properties']['name'] !== null && $r->hasHeader('Authorization', 'Bearer t'));
        Http::assertSent(fn (HttpRequest $r) => str_contains($r->url(), 'api.instantly.ai/api/v2/leads') && $r['email'] === 'a@good.pk' && $r['campaign'] === 'camp-1');
        Http::assertNotSent(fn (HttpRequest $r) => str_contains($r->url(), 'instantly') && $r['email'] === 'info@risky.pk');
    }

    public function test_member_can_push_but_not_manage(): void
    {
        $owner = $this->makeUser('owner');
        $member = $this->makeUser('member', \App\Models\Workspace::find($owner->current_workspace_id));
        $this->actingAs($member)->spa()->postJson('/api/v1/integrations', ['kind' => 'hubspot', 'name' => 'x', 'config' => ['token' => 't']])->assertForbidden();
        $this->actingAs($member)->spa()->getJson('/api/v1/integrations')->assertOk();
    }

    public function test_other_workspace_cannot_use_an_integration(): void
    {
        $owner = $this->makeUser('owner');
        $i = $this->integration($owner, 'hubspot', ['token' => 't']);
        $intruder = $this->makeUser('owner');
        $search = $this->leadsSearchFor($intruder);

        $this->actingAs($intruder)->spa()->postJson("/api/v1/searches/{$search->id}/push", ['integration_id' => $i->id])->assertNotFound();
    }
}
