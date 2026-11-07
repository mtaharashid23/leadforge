<?php

namespace App\Http\Controllers\Api\V1;

use App\Actions\CreateSearch;
use App\Http\Controllers\Controller;
use App\Http\Requests\StoreSearchRequest;
use App\Http\Resources\SearchResource;
use App\Models\Search;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;
use Illuminate\Http\Response;
use Illuminate\Support\Facades\DB;
use Illuminate\Validation\Rule;

/**
 * Saved searches that re-run daily / weekly / monthly (spec §19 Phase 3). Creating one starts the first
 * run now; the worker starts later runs when they are due. Each run marks businesses never seen before.
 */
class SavedSearchController extends Controller
{
    private const STEP = ['daily' => '1 day', 'weekly' => '7 days', 'monthly' => '1 month'];

    public function index(Request $request): JsonResponse
    {
        $rows = DB::table('saved_searches AS s')
            ->leftJoin('searches AS l', 'l.id', '=', 's.last_search_id')
            ->where('s.workspace_id', $request->user()->currentWorkspaceId())
            ->orderByDesc('s.id')
            ->get(['s.id', 's.name', 's.params', 's.profile_id', 's.frequency', 's.active', 's.next_run_at', 's.last_search_id',
                'l.status AS last_status', 'l.progress AS last_progress', 'l.finished_at AS last_finished_at']);

        return response()->json(['data' => $rows->map(fn ($r) => [
            'id' => $r->id, 'name' => $r->name, 'params' => json_decode($r->params, true), 'profile_id' => $r->profile_id,
            'frequency' => $r->frequency, 'active' => (bool) $r->active, 'next_run_at' => $r->next_run_at,
            'last_search' => $r->last_search_id ? [
                'id' => $r->last_search_id, 'status' => $r->last_status, 'finished_at' => $r->last_finished_at,
                'new_count' => json_decode($r->last_progress ?? '{}', true)['new_count'] ?? null,
            ] : null,
        ])->values()]);
    }

    public function store(Request $request, CreateSearch $create): JsonResponse
    {
        $ws = $request->user()->currentWorkspaceId();
        $data = $request->validate([
            'name' => ['required', 'string', 'min:2', 'max:120'],
            'frequency' => ['required', Rule::in(array_keys(self::STEP))],
            'params' => ['required', 'array'],
            ...StoreSearchRequest::leadsRules('params', $ws),
        ]);

        [$saved, $search] = DB::transaction(function () use ($request, $data, $ws, $create) {
            $id = DB::table('saved_searches')->insertGetId([
                'workspace_id' => $ws, 'user_id' => $request->user()->id, 'name' => trim($data['name']),
                'params' => json_encode(CreateSearch::normalize($data['params'])), 'profile_id' => $data['params']['profile_id'] ?? null,
                'frequency' => $data['frequency'], 'active' => true,
                'next_run_at' => DB::raw("now() + interval '".self::STEP[$data['frequency']]."'"),
                'created_at' => now(), 'updated_at' => now(),
            ]);
            $search = $create->handle($request->user(), 'leads', $data['params'], $id);
            DB::table('saved_searches')->where('id', $id)->update(['last_search_id' => $search->id]);

            return [$id, $search];
        });

        return response()->json(['data' => ['id' => $saved, 'first_search' => new SearchResource($search)]], 201);
    }

    public function update(Request $request, int $saved): JsonResponse
    {
        $row = $this->find($request, $saved);
        $data = $request->validate([
            'name' => ['sometimes', 'string', 'min:2', 'max:120'],
            'frequency' => ['sometimes', Rule::in(array_keys(self::STEP))],
            'active' => ['sometimes', 'boolean'],
        ]);
        $sets = array_intersect_key($data, array_flip(['name', 'frequency', 'active'])) + ['updated_at' => now()];
        if (($data['active'] ?? false) && ! $row->active) {
            $sets['next_run_at'] = DB::raw("now() + interval '".self::STEP[$data['frequency'] ?? $row->frequency]."'");
        }
        DB::table('saved_searches')->where('id', $row->id)->update($sets);

        return response()->json(['data' => ['id' => $row->id]]);
    }

    public function runNow(Request $request, int $saved): JsonResponse
    {
        $row = $this->find($request, $saved);
        DB::table('saved_searches')->where('id', $row->id)->update(['next_run_at' => DB::raw('now()'), 'active' => true, 'updated_at' => now()]);

        return response()->json(['data' => ['id' => $row->id, 'status' => 'starting within a minute']], 202);
    }

    public function destroy(Request $request, int $saved): Response
    {
        DB::table('saved_searches')->where('id', $this->find($request, $saved)->id)->delete(); // past runs stay

        return response()->noContent();
    }

    /** Scheduled runs that found new businesses and were not opened yet. */
    public function notifications(Request $request): JsonResponse
    {
        $rows = Search::inWorkspace($request->user()->currentWorkspaceId())
            ->whereNotNull('saved_search_id')->where('status', 'done')->whereNull('viewed_at')
            ->whereRaw("coalesce((progress->>'new_count')::int, 0) > 0")
            ->latest('id')->limit(10)->get();

        $items = $rows->map(fn (Search $s) => [
            'search_id' => $s->id, 'keywords' => $s->params['keywords'] ?? [], 'place' => $s->params['place_label'] ?? null,
            'new_count' => (int) ($s->progress['new_count'] ?? 0), 'finished_at' => $s->finished_at?->toIso8601String(),
        ])->values();
        $changes = self::pipelineChanges($request->user()->currentWorkspaceId());

        return response()->json(['data' => $items, 'changes' => $changes, 'meta' => ['count' => $items->count() + $changes->count()]]);
    }

    /**
     * Phase 4 change monitoring: recent, unseen signals on leads in the pipeline (kept, contacted, replied),
     * newest first. Each links to the lead inside its latest search.
     */
    private static function pipelineChanges(int $workspaceId): \Illuminate\Support\Collection
    {
        return DB::table('business_signals AS g')->join('businesses AS b', 'b.id', '=', 'g.business_id')
            ->where('g.workspace_id', $workspaceId)->where('b.workspace_id', $workspaceId)
            ->whereIn('g.kind', ['site_changed', 'hiring', 'new_domain', 'closed'])
            ->whereNull('g.seen_at')->where('g.detected_at', '>=', now()->subDays(14))->where('b.status', '<>', 'suppressed')
            ->where(fn ($q) => $q->whereIn('b.status', ['contacted', 'replied'])
                ->orWhere(fn ($k) => $k->where('b.status', 'new')->whereExists(fn ($f) => $f->from('lead_feedback')
                    ->whereColumn('lead_feedback.business_id', 'b.id')->where('lead_feedback.label', 'keep'))))
            ->orderByDesc('g.detected_at')->limit(15)
            ->get(['g.id', 'g.business_id', 'g.kind', 'g.summary', 'g.detected_at', 'b.name'])
            ->map(fn ($r) => [
                'signal_id' => $r->id, 'business_id' => $r->business_id, 'name' => $r->name, 'kind' => $r->kind, 'summary' => $r->summary,
                'detected_at' => $r->detected_at,
                'search_id' => DB::table('search_business')->where('business_id', $r->business_id)->max('search_id'),
            ])->values();
    }

    /** Mark change notifications as seen (only this workspace's). */
    public function seen(Request $request): JsonResponse
    {
        $data = $request->validate(['signal_ids' => ['required', 'array', 'max:100'], 'signal_ids.*' => ['integer']]);
        $n = DB::table('business_signals')->where('workspace_id', $request->user()->currentWorkspaceId())
            ->whereIn('id', $data['signal_ids'])->whereNull('seen_at')->update(['seen_at' => now()]);

        return response()->json(['data' => ['marked' => $n]]);
    }

    private function find(Request $request, int $id): object
    {
        return DB::table('saved_searches')->where('workspace_id', $request->user()->currentWorkspaceId())->where('id', $id)->first()
            ?? abort(404);
    }
}
