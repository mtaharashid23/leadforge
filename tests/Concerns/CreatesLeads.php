<?php

namespace Tests\Concerns;

use App\Models\Business;
use App\Models\BusinessContact;
use App\Models\Search;
use App\Models\User;
use Illuminate\Support\Facades\DB;

trait CreatesLeads
{
    protected function leadsSearchFor(User $user, array $params = []): Search
    {
        return app(\App\Actions\CreateSearch::class)->handle($user, 'leads', array_merge([
            'keywords' => ['dentist'],
            'lat' => 24.86,
            'lng' => 67.01,
            'radius_km' => 3,
            'country' => 'PK',
            'sources' => ['maps', 'osm'],
        ], $params));
    }

    protected function makeBusiness(Search $search, array $attrs = [], array $contacts = []): Business
    {
        $b = new Business;
        $b->forceFill(array_merge([
            'workspace_id' => $search->workspace_id,
            'stable_id' => 'b_'.substr(md5(uniqid('', true)), 0, 14),
            'name' => 'Clinic '.uniqid(),
            'name_norm' => 'clinic',
            'primary_category' => 'Dentist',
            'categories' => ['Dentist'],
            'address' => 'Shahrah-e-Faisal, Karachi',
            'lat' => 24.86,
            'lng' => 67.01,
            'score' => 50,
            'score_breakdown' => [],
            'status' => 'new',
            'enrich_status' => 'done',
            'provenance' => ['name' => ['source' => 'google_maps', 'at' => now()->toIso8601String()]],
            'first_seen_at' => now(),
            'last_seen_at' => now(),
        ], $attrs))->save();

        DB::table('search_business')->insert(['search_id' => $search->id, 'business_id' => $b->id]);

        foreach ($contacts as $c) {
            [$kind, $value] = $c;
            (new BusinessContact)->forceFill(array_merge([
                'business_id' => $b->id, 'kind' => $kind, 'value' => $value,
                'source' => 'website', 'checked_at' => now(),
            ], $c[2] ?? []))->save();
        }

        return $b->refresh();
    }
}
