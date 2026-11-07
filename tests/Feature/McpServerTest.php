<?php

namespace Tests\Feature;

use App\Models\Membership;
use App\Models\Search;
use App\Models\User;
use App\Models\Workspace;
use Illuminate\Foundation\Testing\RefreshDatabase;
use Illuminate\Support\Facades\Http;
use Tests\Concerns\CreatesLeads;
use Tests\Concerns\CreatesWorkspaceUsers;
use Tests\TestCase;

/** MCP server (Phase 4 Task 8): tokens, workspace binding, role + ability gates, tools over real HTTP. */
class McpServerTest extends TestCase
{
    use CreatesLeads, CreatesWorkspaceUsers, RefreshDatabase;

    private int $rpc = 0;

    private function token(User $user, bool $write = false): string
    {
        $res = $this->actingAs($user)->spa()->postJson('/api/v1/mcp/tokens', ['name' => 'Claude', 'write' => $write])->assertCreated();
        $this->app['auth']->forgetGuards(); // the next request must authenticate with the token alone

        return $res->json('data.plain_text');
    }

    private function mcp(string $token, string $method, array $params = []): \Illuminate\Testing\TestResponse
    {
        $this->app['auth']->forgetGuards();

        return $this->withHeaders(['Authorization' => "Bearer {$token}", 'Accept' => 'application/json, text/event-stream'])
            ->postJson('/mcp', ['jsonrpc' => '2.0', 'id' => ++$this->rpc, 'method' => $method, 'params' => $params]);
    }

    private function callTool(string $token, string $tool, array $args = []): array
    {
        $res = $this->mcp($token, 'tools/call', ['name' => $tool, 'arguments' => $args])->assertOk();

        return $res->json('result');
    }

    private function toolNames(string $token): array
    {
        return collect($this->mcp($token, 'tools/list')->assertOk()->json('result.tools'))->pluck('name')->sort()->values()->all();
    }

    public function test_tokens_are_per_user_and_workspace_shown_once_and_revocable(): void
    {
        $member = $this->makeUser('member');
        $api = $this->actingAs($member)->spa();
        $created = $api->postJson('/api/v1/mcp/tokens', ['name' => 'Claude Desktop', 'write' => true])->assertCreated();
        $this->assertStringContainsString('|', $created->json('data.plain_text'));
        $created->assertJsonPath('data.access', 'read_write');

        $list = $api->getJson('/api/v1/mcp/tokens')->assertOk();
        $list->assertJsonCount(1, 'data')->assertJsonMissingPath('data.0.plain_text')->assertJsonPath('meta.endpoint', url('/mcp'));

        $api->deleteJson('/api/v1/mcp/tokens/'.$created->json('data.id'))->assertNoContent();
        $this->assertSame(0, $member->tokens()->count());
    }

    public function test_nobody_can_revoke_someone_elses_token(): void
    {
        $owner = $this->makeUser('owner');
        $theirs = $this->makeUser('member')->createToken('Claude', ['mcp:read'])->accessToken;
        $theirs->forceFill(['workspace_id' => $owner->current_workspace_id])->save(); // even in the same workspace
        $this->actingAs($owner)->spa()->deleteJson("/api/v1/mcp/tokens/{$theirs->id}")->assertNotFound();
        $this->assertNotNull($theirs->fresh());
    }

    public function test_viewers_get_no_token(): void
    {
        $this->actingAs($this->makeUser('viewer'))->spa()->postJson('/api/v1/mcp/tokens', ['name' => 'x'])->assertForbidden();
    }

    public function test_the_endpoint_needs_an_mcp_token_and_tokens_never_work_on_the_rest_api(): void
    {
        $owner = $this->makeUser('owner');
        $this->actingAs($owner)->postJson('/mcp', ['jsonrpc' => '2.0', 'id' => 1, 'method' => 'tools/list'])->assertUnauthorized();
        $this->app['auth']->forgetGuards();
        $this->postJson('/mcp', ['jsonrpc' => '2.0', 'id' => 1, 'method' => 'tools/list'])->assertUnauthorized();

        $token = $this->token($owner);
        $this->withHeaders(['Authorization' => "Bearer {$token}"])->getJson('/api/v1/searches')->assertForbidden()
            ->assertJsonPath('code', 'token_not_allowed');
    }

    public function test_read_tools_see_only_the_token_workspace(): void
    {
        $owner = $this->makeUser('owner');
        $search = $this->leadsSearchFor($owner);
        $best = $this->makeBusiness($search, ['name' => 'Smile Dental', 'score' => 90, 'email' => 'hi@smile.pk', 'status' => 'contacted'], [['email', 'hi@smile.pk']]);
        $this->makeBusiness($search, ['name' => 'Quiet Clinic', 'score' => 40]);
        $token = $this->token($owner);

        // the user switches the browser to another workspace: the token keeps its own
        $other = Workspace::create(['name' => 'Other']);
        Membership::create(['user_id' => $owner->id, 'workspace_id' => $other->id, 'role' => 'owner']);
        $owner->forceFill(['current_workspace_id' => $other->id])->save();
        $foreignSearch = $this->leadsSearchFor($owner->fresh());
        $this->makeBusiness($foreignSearch, ['name' => 'Elsewhere Dental', 'score' => 99]);

        $this->assertSame(['find_leads', 'get_lead', 'list_searches', 'pipeline_summary'], $this->toolNames($token));

        $searches = $this->callTool($token, 'list_searches')['structuredContent']['searches'];
        $this->assertSame([$search->id], array_column($searches, 'id'));

        $found = $this->callTool($token, 'find_leads', ['has_email' => true])['structuredContent'];
        $this->assertSame(1, $found['total_matching']);
        $this->assertSame('Smile Dental', $found['leads'][0]['name']);
        $this->assertStringEndsWith("/searches/{$search->id}?lead={$best->id}", $found['leads'][0]['url']);
        $all = $this->callTool($token, 'find_leads')['structuredContent'];
        $this->assertSame(['Smile Dental', 'Quiet Clinic'], array_column($all['leads'], 'name'));

        $lead = $this->callTool($token, 'get_lead', ['id' => $best->id])['structuredContent'];
        $this->assertSame('hi@smile.pk', $lead['contacts'][0]['value']);
        $foreign = $this->callTool($token, 'get_lead', ['id' => Search::find($foreignSearch->id)->id + 1000]);
        $this->assertTrue($foreign['isError']);

        $pipe = $this->callTool($token, 'pipeline_summary')['structuredContent'];
        $this->assertSame(1, $pipe['columns']['contacted']['count']);
        $this->assertSame($other->id, $owner->fresh()->current_workspace_id); // the browser's workspace choice is untouched
    }

    public function test_start_search_needs_a_write_token_and_creates_the_search_in_the_token_workspace(): void
    {
        Http::fake(['nominatim.openstreetmap.org/*' => Http::response([[
            'display_name' => 'Gulberg, Lahore, Punjab, Pakistan', 'lat' => '31.52', 'lon' => '74.35',
            'address' => ['country_code' => 'pk'], 'addresstype' => 'suburb', 'place_rank' => 18,
        ]])]);
        $member = $this->makeUser('member');
        $read = $this->token($member);
        $this->assertNotContains('start_search', $this->toolNames($read));
        $this->mcp($read, 'tools/call', ['name' => 'start_search', 'arguments' => ['keywords' => ['dentist'], 'place' => 'Gulberg, Lahore']])
            ->assertStatus(400)->assertJsonPath('error.message', 'Tool [start_search] not found.'); // hidden, so not callable
        $this->assertSame(0, Search::count());

        $write = $this->token($member, true);
        $this->assertContains('start_search', $this->toolNames($write));
        $res = $this->callTool($write, 'start_search', ['keywords' => ['dentist'], 'place' => 'Gulberg, Lahore', 'radius_km' => 2]);
        $this->assertFalse($res['isError'] ?? false);
        $search = Search::findOrFail($res['structuredContent']['search']['id']);
        $this->assertSame($member->current_workspace_id, $search->workspace_id);
        $this->assertSame(['dentist'], $search->params['keywords']);
        $this->assertSame('PK', $search->params['country']);
        $this->assertSame(2, (int) $search->params['radius_km']);
    }

    public function test_a_whole_country_is_not_a_search_place(): void
    {
        Http::fake(['nominatim.openstreetmap.org/*' => Http::response([[
            'display_name' => 'Pakistan', 'lat' => '30', 'lon' => '70', 'address' => ['country_code' => 'pk'], 'addresstype' => 'country', 'place_rank' => 4,
        ]])]);
        $token = $this->token($this->makeUser('owner'), true);
        $res = $this->callTool($token, 'start_search', ['keywords' => ['dentist'], 'place' => 'Pakistan']);
        $this->assertTrue($res['isError']);
        $this->assertStringContainsString('city or neighbourhood', $res['content'][0]['text']);
        $this->assertSame(0, Search::count());
    }

    public function test_losing_the_workspace_or_the_role_closes_the_door(): void
    {
        $member = $this->makeUser('member');
        $token = $this->token($member);
        Membership::where('user_id', $member->id)->update(['role' => 'viewer']);
        $this->mcp($token, 'tools/list')->assertForbidden(); // viewers cannot export, so no MCP either
        Membership::where('user_id', $member->id)->delete();
        $this->mcp($token, 'tools/list')->assertForbidden()->assertJsonPath('code', 'workspace_gone');
    }
}
