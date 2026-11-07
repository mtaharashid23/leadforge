<?php

namespace Tests\Feature;

use App\Models\WorkerJob;
use Illuminate\Foundation\Testing\RefreshDatabase;
use Illuminate\Support\Facades\Cache;
use Illuminate\Support\Facades\Http;
use Tests\Concerns\CreatesWorkspaceUsers;
use Tests\TestCase;

class LeadSearchTest extends TestCase
{
    use CreatesWorkspaceUsers, RefreshDatabase;

    private function payload(array $params = []): array
    {
        return ['type' => 'leads', 'params' => array_merge([
            'keywords' => [' Dentist ', 'dental clinic'],
            'lat' => 24.8607, 'lng' => 67.0011, 'radius_km' => 5,
            'country' => 'pk', 'sources' => ['maps', 'osm'],
        ], $params)];
    }

    public function test_leads_search_queues_orchestrator_with_normalised_params(): void
    {
        $user = $this->makeUser('member');

        $res = $this->actingAs($user)->spa()->postJson('/api/v1/searches', $this->payload())->assertCreated();

        $res->assertJsonPath('data.type', 'leads')
            ->assertJsonPath('data.params.keywords', ['dentist', 'dental clinic'])
            ->assertJsonPath('data.params.country', 'PK')
            ->assertJsonPath('data.params.sources', ['maps', 'osm']);
        $job = WorkerJob::where('search_id', $res->json('data.id'))->sole();
        $this->assertSame('search.orchestrate', $job->type);
        $this->assertSame(['search_id' => $res->json('data.id')], $job->payload);
    }

    public function test_every_accepted_source_survives_normalisation(): void
    {
        // Live (Phase 4): "commoncrawl" passed validation but normalise() dropped it, so the search ran with no source.
        $user = $this->makeUser('member');
        $res = $this->actingAs($user)->spa()->postJson('/api/v1/searches', $this->payload(['sources' => ['maps', 'osm', 'fsq', 'commoncrawl']]))->assertCreated();
        $res->assertJsonPath('data.params.sources', ['maps', 'osm', 'fsq', 'commoncrawl']);
    }

    public function test_leads_search_validation(): void
    {
        $user = $this->makeUser('member');
        $cases = [
            ['keywords' => []],
            ['keywords' => ['a', 'b', 'c', 'd', 'e', 'f']],
            ['lat' => 91],
            ['radius_km' => 0.2],
            ['radius_km' => 30],
            ['country' => 'PAK'],
            ['sources' => []],
            ['sources' => ['linkedin']],
        ];
        foreach ($cases as $override) {
            $this->actingAs($user)->spa()->postJson('/api/v1/searches', $this->payload($override))
                ->assertStatus(422);
        }
        $this->assertSame(0, WorkerJob::count());
    }

    public function test_geocode_proxies_nominatim_and_caches(): void
    {
        Cache::flush();
        Http::fake(['nominatim.openstreetmap.org/*' => Http::response([
            ['display_name' => 'Karachi, Sindh, Pakistan', 'lat' => '24.8607', 'lon' => '67.0011', 'address' => ['country_code' => 'pk']],
        ])]);
        $user = $this->makeUser('member');

        $this->actingAs($user)->spa()->getJson('/api/v1/geocode?q=Karachi')
            ->assertOk()
            ->assertJsonPath('data.0.label', 'Karachi, Sindh, Pakistan')
            ->assertJsonPath('data.0.lat', 24.8607)
            ->assertJsonPath('data.0.country', 'PK');
        $this->actingAs($user)->spa()->getJson('/api/v1/geocode?q=karachi')->assertOk();

        Http::assertSentCount(1);
        Http::assertSent(fn ($r) => str_contains($r->header('User-Agent')[0] ?? '', 'LeadForge'));
    }

    public function test_geocode_says_whether_a_place_is_a_whole_country_or_region(): void
    {
        Cache::flush();
        Http::fake(['nominatim.openstreetmap.org/*' => Http::response([
            ['display_name' => 'United States', 'lat' => '39.78', 'lon' => '-100.44', 'addresstype' => 'country', 'place_rank' => 4, 'address' => ['country_code' => 'us']],
            ['display_name' => 'Texas, United States', 'lat' => '31.26', 'lon' => '-98.54', 'addresstype' => 'state', 'place_rank' => 8, 'address' => ['country_code' => 'us']],
            ['display_name' => 'Austin, Texas, United States', 'lat' => '30.27', 'lon' => '-97.74', 'addresstype' => 'city', 'place_rank' => 16, 'address' => ['country_code' => 'us']],
        ])]);

        $res = $this->actingAs($this->makeUser('member'))->spa()->getJson('/api/v1/geocode?q=united')->assertOk();

        $this->assertSame(['country', 'region', 'local'], array_column($res->json('data'), 'scope'));
    }

    public function test_geocode_prefers_country_and_falls_back_to_worldwide(): void
    {
        Cache::flush();
        Http::fake(function ($request) {
            if (str_contains($request->url(), 'countrycodes=pk')) {
                return Http::response([]); // nothing in Pakistan
            }

            return Http::response([['display_name' => 'Clifton, Bristol, UK', 'lat' => '51.45', 'lon' => '-2.61', 'address' => ['country_code' => 'gb']]]);
        });
        $user = $this->makeUser('member');

        $this->actingAs($user)->spa()->getJson('/api/v1/geocode?q=Clifton&country=PK')
            ->assertOk()->assertJsonPath('data.0.country', 'GB');

        Http::assertSentCount(3); // Nominatim (PK) → Photon → Nominatim (worldwide)
        Http::assertSent(fn ($r) => str_contains($r->url(), 'countrycodes=pk'));
    }

    public function test_geocode_falls_back_to_photon_when_nominatim_fails_and_does_not_cache_failures(): void
    {
        Cache::flush();
        Http::fake([
            'nominatim.openstreetmap.org/*' => Http::response('busy', 503),
            'photon.komoot.io/*' => Http::response(['features' => [
                ['geometry' => ['coordinates' => [67.03, 24.82]], 'properties' => ['name' => 'Clifton', 'city' => 'Karachi', 'country' => 'Pakistan', 'countrycode' => 'PK']],
                ['geometry' => ['coordinates' => [-2.61, 51.45]], 'properties' => ['name' => 'Clifton', 'city' => 'Bristol', 'country' => 'United Kingdom', 'countrycode' => 'GB']],
            ]]),
        ]);
        $user = $this->makeUser('member');

        $this->actingAs($user)->spa()->getJson('/api/v1/geocode?q=Clifton&country=PK&lat=24.86&lng=67.01')
            ->assertOk()
            ->assertJsonCount(1, 'data')
            ->assertJsonPath('data.0.label', 'Clifton, Karachi, Pakistan');
        Http::assertSent(fn ($r) => str_contains($r->url(), 'photon.komoot.io') && str_contains($r->url(), 'lat=24.86'));
    }

    public function test_geocode_all_upstreams_down_returns_empty_and_is_not_cached(): void
    {
        Cache::flush();
        Http::fake(['*' => Http::response('down', 503)]);
        $user = $this->makeUser('member');

        $this->actingAs($user)->spa()->getJson('/api/v1/geocode?q=Karachi')->assertOk()->assertJsonCount(0, 'data');

        $this->assertNull(Cache::get('geocode:v2:'.md5('karachi|')));
    }

    public function test_geocode_requires_permission(): void
    {
        $viewer = $this->makeUser('viewer');
        $this->actingAs($viewer)->spa()->getJson('/api/v1/geocode?q=Karachi')->assertForbidden();
    }

    public function test_geocode_rejects_short_query(): void
    {
        $member = $this->makeUser('member');
        $this->actingAs($member)->spa()->getJson('/api/v1/geocode?q=a')->assertStatus(422);
    }
}
