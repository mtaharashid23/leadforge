<?php

namespace App\Actions;

use App\Models\Search;
use App\Models\User;
use App\Models\WorkerJob;
use Illuminate\Support\Facades\DB;
use InvalidArgumentException;

class CreateSearch
{
    /** search type (API) → first worker job type (contracts/job-types.json) */
    private const FIRST_JOB = [
        'demo' => 'demo.count',
        'leads' => 'search.orchestrate',
    ];

    /** @param array<string, mixed> $params already validated */
    public function handle(User $user, string $type, array $params): Search
    {
        $jobType = self::FIRST_JOB[$type] ?? throw new InvalidArgumentException("Unknown search type [$type]");
        $workspaceId = $user->currentWorkspaceId() ?? throw new InvalidArgumentException('User has no current workspace');

        $params = $type === 'leads' ? $this->leadsParams($params) : [
            'steps' => (int) $params['steps'],
            'step_seconds' => $params['step_seconds'] ?? 1,
        ];

        return DB::transaction(function () use ($user, $type, $params, $workspaceId, $jobType) {
            $search = new Search;
            $search->forceFill([
                'workspace_id' => $workspaceId,
                'user_id' => $user->id,
                'type' => $type,
                'params' => $params,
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
    private function leadsParams(array $p): array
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
            'sources' => array_values(array_intersect(['maps', 'osm', 'fsq'], $p['sources'])),
        ];
    }
}
