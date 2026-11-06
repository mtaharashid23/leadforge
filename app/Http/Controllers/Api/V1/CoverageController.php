<?php

namespace App\Http\Controllers\Api\V1;

use App\Http\Controllers\Controller;
use App\Models\Business;
use App\Models\Search;
use App\Support\Suppression;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;

/** Coverage cells + lead pins for the search map (spec §4.3, §23.2). Coverage is an indicator band, not a promise. */
class CoverageController extends Controller
{
    private const MAX_POINTS = 3000;

    public function __invoke(Request $request, int $search): JsonResponse
    {
        $workspaceId = $request->user()->currentWorkspaceId();
        $search = Search::inWorkspace($workspaceId)->findOrFail($search);

        $cells = DB::table('coverage_cells')->where('search_id', $search->id)->orderBy('id')->get()
            ->map(fn ($c) => [
                'lat' => (float) $c->lat, 'lng' => (float) $c->lng, 'size_m' => (float) $c->size_m,
                'found' => (int) $c->found, 'by_source' => json_decode($c->by_source, true),
                'overlap' => json_decode($c->pair_overlap, true), 'estimate' => $c->estimate !== null ? (int) $c->estimate : null,
                'coverage' => $c->coverage !== null ? round((float) $c->coverage, 3) : null, 'band' => $c->band, 'basis' => $c->basis,
            ]);

        $points = Business::query()->inWorkspace($workspaceId)
            ->whereIn('businesses.id', fn ($s) => $s->select('business_id')->from('search_business')->where('search_id', $search->id))
            ->whereNotNull('businesses.lat')
            ->tap(fn ($q) => Suppression::excludeFrom($q))
            ->orderByDesc('businesses.score')
            ->limit(self::MAX_POINTS)
            ->get(['businesses.id', 'businesses.name', 'businesses.lat', 'businesses.lng', 'businesses.score', 'businesses.tier'])
            ->map(fn (Business $b) => ['id' => $b->id, 'name' => $b->name, 'lat' => $b->lat, 'lng' => $b->lng, 'score' => $b->score, 'tier' => $b->tier]);

        return response()->json(['data' => [
            'summary' => $search->progress['coverage'] ?? null,
            'center' => ['lat' => $search->params['lat'] ?? null, 'lng' => $search->params['lng'] ?? null, 'radius_km' => $search->params['radius_km'] ?? null],
            'cells' => $cells->values(),
            'points' => $points->values(),
        ]]);
    }
}
