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
    ];

    /** @param array<string, mixed> $params already validated */
    public function handle(User $user, string $type, array $params): Search
    {
        $jobType = self::FIRST_JOB[$type] ?? throw new InvalidArgumentException("Unknown search type [$type]");
        $workspaceId = $user->currentWorkspaceId() ?? throw new InvalidArgumentException('User has no current workspace');

        $params = [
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

            (new WorkerJob)->forceFill([
                'workspace_id' => $workspaceId,
                'search_id' => $search->id,
                'type' => $jobType,
                'payload' => ['search_id' => $search->id, ...$params],
            ])->save();

            return $search->refresh();
        });
    }
}
