<?php

namespace App\Http\Controllers\Api\V1;

use App\Http\Controllers\Controller;
use App\Models\Business;
use App\Models\MergeCandidate;
use App\Models\MergeLog;
use App\Models\Search;
use App\Models\WorkerJob;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;

/**
 * Review queue for possible duplicates (spec §9 step 4). Listing and "not the same" are handled here;
 * merge and undo are queued as worker jobs so the single merge implementation (workers) does the work.
 */
class DuplicateController extends Controller
{
    public function index(Request $request, int $search): JsonResponse
    {
        $workspaceId = $request->user()->currentWorkspaceId();
        $search = Search::inWorkspace($workspaceId)->findOrFail($search);

        $pending = MergeCandidate::inWorkspace($workspaceId)
            ->where('search_id', $search->id)
            ->whereIn('status', ['pending', 'merging'])
            ->whereNotNull('business_a_id')->whereNotNull('business_b_id')
            ->with(['businessA.sourceRecords:id,source', 'businessB.sourceRecords:id,source'])
            ->orderByDesc('score')->orderBy('id')
            ->limit(200)->get();

        $merges = MergeLog::inWorkspace($workspaceId)
            ->where('search_id', $search->id)
            ->with('survivor:id,name')
            ->latest('id')->limit(30)->get();
        $undoing = WorkerJob::where('workspace_id', $workspaceId)->where('type', 'resolve.unmerge')
            ->whereIn('status', ['queued', 'running'])->get()->pluck('payload.merge_log_id')->all();

        return response()->json([
            'data' => $pending->map(fn (MergeCandidate $c) => [
                'id' => $c->id,
                'score' => $c->score,
                'status' => $c->status,
                'distance_m' => $c->features['dist_m'] ?? null,
                'name_similarity' => $c->features['name_sim'] ?? null,
                'same_phone' => (bool) ($c->features['same_phone'] ?? false),
                'same_domain' => (bool) ($c->features['same_domain'] ?? false),
                'conflict' => $c->features['conflict'] ?? null,
                'a' => $this->summary($c->businessA),
                'b' => $this->summary($c->businessB),
            ])->values(),
            'meta' => [
                'merges' => $merges->map(fn (MergeLog $m) => [
                    'id' => $m->id,
                    'mode' => $m->mode,
                    'score' => $m->score,
                    'survivor' => $m->survivor ? ['id' => $m->survivor->id, 'name' => $m->survivor->name] : null,
                    'merged_name' => $m->snapshot['merged']['name'] ?? null,
                    'created_at' => $m->created_at?->toIso8601String(),
                    'undone_at' => $m->undone_at?->toIso8601String(),
                    'undoing' => in_array($m->id, $undoing, true),
                ])->values(),
            ],
        ]);
    }

    public function merge(Request $request, int $candidate): JsonResponse
    {
        $workspaceId = $request->user()->currentWorkspaceId();
        $c = DB::transaction(function () use ($request, $workspaceId, $candidate) {
            $c = MergeCandidate::inWorkspace($workspaceId)->lockForUpdate()->findOrFail($candidate);
            abort_unless($c->status === 'pending' && $c->business_a_id && $c->business_b_id, 409, 'This pair was already decided.');
            $c->forceFill(['status' => 'merging'])->save();
            (new WorkerJob)->forceFill([
                'workspace_id' => $workspaceId,
                'search_id' => $c->search_id,
                'type' => 'resolve.merge',
                'payload' => ['search_id' => $c->search_id, 'candidate_id' => $c->id, 'user_id' => $request->user()->id],
                'idempotency_key' => 'merge:'.$c->id,
            ])->save();

            return $c;
        });

        return response()->json(['data' => ['id' => $c->id, 'status' => 'merging']], 202);
    }

    public function reject(Request $request, int $candidate): JsonResponse
    {
        $workspaceId = $request->user()->currentWorkspaceId();
        $c = DB::transaction(function () use ($request, $workspaceId, $candidate) {
            $c = MergeCandidate::inWorkspace($workspaceId)->lockForUpdate()->findOrFail($candidate);
            abort_unless($c->status === 'pending', 409, 'This pair was already decided.');
            $c->forceFill(['status' => 'rejected', 'decided_by' => $request->user()->id, 'decided_at' => now()])->save();

            return $c;
        });

        return response()->json(['data' => ['id' => $c->id, 'status' => 'rejected']]);
    }

    public function undo(Request $request, int $merge): JsonResponse
    {
        $workspaceId = $request->user()->currentWorkspaceId();
        $log = MergeLog::inWorkspace($workspaceId)->findOrFail($merge);
        abort_if($log->undone_at !== null, 409, 'This merge was already undone.');
        abort_if($log->survivor_id === null, 409, 'The merged lead no longer exists, so this cannot be undone.');

        WorkerJob::query()->insertOrIgnore([
            'workspace_id' => $workspaceId,
            'search_id' => $log->search_id,
            'type' => 'resolve.unmerge',
            'payload' => json_encode(['search_id' => $log->search_id, 'merge_log_id' => $log->id]),
            'idempotency_key' => 'unmerge:'.$log->id,
            'created_at' => now(),
            'updated_at' => now(),
        ]);

        return response()->json(['data' => ['id' => $log->id, 'status' => 'undoing']], 202);
    }

    /** @return array<string, mixed>|null */
    private function summary(?Business $b): ?array
    {
        return $b ? [
            'id' => $b->id, 'name' => $b->name, 'category' => $b->primary_category, 'address' => $b->address,
            'phone' => $b->phone_e164, 'website' => $b->website, 'domain' => $b->domain, 'email' => $b->email,
            'rating' => $b->rating, 'lat' => $b->lat, 'lng' => $b->lng,
            'sources' => $b->sourceRecords->pluck('source')->unique()->values(),
        ] : null;
    }
}
