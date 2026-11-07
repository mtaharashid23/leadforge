<?php

namespace App\Http\Controllers\Api\V1;

use App\Http\Controllers\Controller;
use App\Models\Business;
use App\Models\Search;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;
use Illuminate\Http\Response;
use Illuminate\Support\Facades\DB;
use Illuminate\Validation\Rule;

/**
 * Keep / maybe / reject labels (spec §10). Each change queues one re-learn per workspace + profile and
 * 30-second window, so labelling many leads quickly triggers a single retrain.
 */
class FeedbackController extends Controller
{
    public const REASONS = ['wrong_industry', 'wrong_area', 'too_big', 'too_small', 'already_has_it', 'no_contact', 'closed', 'duplicate', 'other'];

    public function store(Request $request, int $lead): JsonResponse
    {
        $workspaceId = $request->user()->currentWorkspaceId();
        $b = Business::inWorkspace($workspaceId)->findOrFail($lead);
        $data = $request->validate([
            'label' => ['required', Rule::in(['keep', 'maybe', 'reject'])],
            'reasons' => ['sometimes', 'array', 'max:5'], 'reasons.*' => [Rule::in(self::REASONS)],
            'search_id' => ['sometimes', 'nullable', 'integer'],
        ]);
        $search = isset($data['search_id'])
            ? Search::inWorkspace($workspaceId)->find($data['search_id'])
            : Search::inWorkspace($workspaceId)->whereIn('id', DB::table('search_business')->where('business_id', $b->id)->select('search_id'))->latest('id')->first();
        $profileId = $search?->profile_id;

        DB::table('lead_feedback')->upsert([[
            'workspace_id' => $workspaceId, 'business_id' => $b->id, 'search_id' => $search?->id, 'profile_id' => $profileId,
            'label' => $data['label'], 'reasons' => json_encode(array_values(array_unique($data['reasons'] ?? []))),
            'user_id' => $request->user()->id, 'created_at' => now(), 'updated_at' => now(),
        ]], ['workspace_id', 'business_id'], ['search_id', 'profile_id', 'label', 'reasons', 'user_id', 'updated_at']);
        $this->queueLearning($workspaceId, $profileId);

        return response()->json(['data' => ['business_id' => $b->id, 'label' => $data['label'], 'reasons' => $data['reasons'] ?? []]]);
    }

    public function destroy(Request $request, int $lead): Response
    {
        $workspaceId = $request->user()->currentWorkspaceId();
        $b = Business::inWorkspace($workspaceId)->findOrFail($lead);
        $profileId = DB::table('lead_feedback')->where('workspace_id', $workspaceId)->where('business_id', $b->id)->value('profile_id');
        DB::table('lead_feedback')->where('workspace_id', $workspaceId)->where('business_id', $b->id)->delete();
        $this->queueLearning($workspaceId, $profileId);

        return response()->noContent();
    }

    /** The worker stores empty weights when the labels hold no good-vs-bad contrast (e.g. only keeps). */
    private static function learned(object $model): bool
    {
        return ! empty(json_decode((string) $model->weights, true));
    }

    /** Labels so far, the learned model, and (for one search) keep rate per tier — the Phase 3 gate number. */
    public function summary(Request $request): JsonResponse
    {
        $workspaceId = $request->user()->currentWorkspaceId();
        $data = $request->validate(['search_id' => ['sometimes', 'nullable', 'integer']]);
        $search = isset($data['search_id']) ? Search::inWorkspace($workspaceId)->findOrFail($data['search_id']) : null;
        $profileKey = $search?->profile_id ?? 0;

        $model = DB::table('feedback_models')->where('workspace_id', $workspaceId)->whereIn('profile_id', array_unique([$profileKey, 0]))
            ->orderByDesc('profile_id')->get()->first(fn ($m) => $m->labels >= 5 && self::learned($m)) ?? DB::table('feedback_models')->where('workspace_id', $workspaceId)->where('profile_id', 0)->first();
        $counts = DB::table('lead_feedback')->where('workspace_id', $workspaceId)->selectRaw('label, count(*) AS n')->groupBy('label')->pluck('n', 'label');

        $tiers = null;
        if ($search) {
            $tiers = DB::table('search_business AS sb')->join('businesses AS b', 'b.id', '=', 'sb.business_id')
                ->leftJoin('lead_feedback AS f', fn ($j) => $j->on('f.business_id', '=', 'b.id')->where('f.workspace_id', $workspaceId))
                ->where('sb.search_id', $search->id)
                ->selectRaw("coalesce(b.tier, 'low') AS tier, count(*) AS leads, count(f.id) AS labelled,
                             sum(CASE WHEN f.label = 'keep' THEN 1 ELSE 0 END) AS keep, sum(CASE WHEN f.label = 'maybe' THEN 1 ELSE 0 END) AS maybe,
                             sum(CASE WHEN f.label = 'reject' THEN 1 ELSE 0 END) AS reject")
                ->groupBy('tier')->get();
        }

        return response()->json(['data' => [
            'counts' => ['keep' => (int) ($counts['keep'] ?? 0), 'maybe' => (int) ($counts['maybe'] ?? 0), 'reject' => (int) ($counts['reject'] ?? 0)],
            'model' => $model ? [
                'scope' => $model->profile_id ? 'profile' : 'workspace', 'labels' => $model->labels, 'active' => $model->labels >= 5 && self::learned($model),
                'needs_contrast' => $model->labels >= 5 && ! self::learned($model),
                'changes' => json_decode($model->changes, true), 'suggested_exclusions' => json_decode($model->suggested_exclusions, true),
                'updated_at' => $model->updated_at,
            ] : null,
            'tiers' => $tiers,
            'reasons' => self::REASONS,
        ]]);
    }

    private function queueLearning(int $workspaceId, ?int $profileId): void
    {
        $window = intdiv(now()->timestamp, 30);
        DB::table('worker_jobs')->insertOrIgnore([
            'workspace_id' => $workspaceId, 'type' => 'feedback.learn',
            'payload' => json_encode(['profile_id' => $profileId]),
            'idempotency_key' => "learn:{$workspaceId}:".($profileId ?? 0).":{$window}",
            'run_after' => now()->setTimestamp(($window + 1) * 30), // after the window closes, so every label in it counts
            'created_at' => now(), 'updated_at' => now(),
        ]);
    }
}
