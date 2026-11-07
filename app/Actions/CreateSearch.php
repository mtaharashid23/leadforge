<?php

namespace App\Actions;

use App\Models\NicheProfile;
use App\Models\Search;
use App\Models\User;
use App\Models\WorkerJob;
use Illuminate\Support\Facades\DB;
use InvalidArgumentException;

class CreateSearch
{
    /** Lead sources a search may use; the request rule and the normaliser both read this list. */
    public const SOURCES = ['maps', 'osm', 'fsq', 'commoncrawl'];

    /** search type (API) → first worker job type (contracts/job-types.json) */
    private const FIRST_JOB = [
        'demo' => 'demo.count',
        'leads' => 'search.orchestrate',
    ];

    /** @param array<string, mixed> $params already validated */
    public function handle(User $user, string $type, array $params, ?int $savedSearchId = null): Search
    {
        $jobType = self::FIRST_JOB[$type] ?? throw new InvalidArgumentException("Unknown search type [$type]");
        $workspaceId = $user->currentWorkspaceId() ?? throw new InvalidArgumentException('User has no current workspace');

        $profile = null;
        if ($type === 'leads' && ! empty($params['profile_id'])) {
            // Only the caller's own workspace; a foreign id is treated as "no such profile".
            $profile = NicheProfile::inWorkspace($workspaceId)->find($params['profile_id'])
                ?? throw new InvalidArgumentException('Unknown profile');
        }
        $params = $type === 'leads' ? $this->leadsParams($params, $profile) : [
            'steps' => (int) $params['steps'],
            'step_seconds' => $params['step_seconds'] ?? 1,
        ];

        return DB::transaction(function () use ($user, $type, $params, $workspaceId, $jobType, $profile, $savedSearchId) {
            $search = new Search;
            $search->forceFill([
                'workspace_id' => $workspaceId,
                'user_id' => $user->id,
                'type' => $type,
                'params' => $params,
                'profile_id' => $profile?->id,
                'saved_search_id' => $savedSearchId,
            ])->save();

            $payload = $type === 'leads' ? ['search_id' => $search->id] : ['search_id' => $search->id, ...$params];
            (new WorkerJob)->forceFill([
                'workspace_id' => $workspaceId,
                'search_id' => $search->id,
                'type' => $jobType,
                'payload' => $payload,
            ])->save();

            return $search->refresh();
        });
    }

    /** @return array<string, mixed> */
    /** Normalised leads params without the profile copy (what a saved search stores). */
    public static function normalize(array $p): array
    {
        return array_diff_key((new self)->leadsParams($p), ['profile' => true]);
    }

    private function leadsParams(array $p, ?NicheProfile $profile = null): array
    {
        $keywords = array_values(array_unique(array_filter(array_map(
            fn ($k) => mb_strtolower(preg_replace('/\s+/', ' ', trim((string) $k))),
            $p['keywords'],
        ))));

        return [
            'keywords' => $keywords,
            'preset' => $p['preset'] ?? null,
            'lat' => round((float) $p['lat'], 6),
            'lng' => round((float) $p['lng'], 6),
            'radius_km' => (float) $p['radius_km'],
            'country' => strtoupper($p['country']),
            'place_label' => $p['place_label'] ?? null,
            'sources' => array_values(array_intersect(self::SOURCES, $p['sources'])),
            'profile' => $profile?->snapshot(),
        ];
    }
}
