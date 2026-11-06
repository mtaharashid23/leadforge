<?php

namespace App\Http\Controllers\Api\V1;

use App\Http\Controllers\Controller;
use App\Http\Resources\LeadResource;
use App\Models\Business;
use App\Models\Search;
use App\Queries\LeadQuery;
use App\Support\Icebreaker;
use App\Support\Suppression;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\AnonymousResourceCollection;
use Illuminate\Http\Response;
use Illuminate\Support\Facades\DB;
use Illuminate\Validation\Rule;

class LeadController extends Controller
{
    public function index(Request $request, int $search): AnonymousResourceCollection
    {
        $search = Search::inWorkspace($request->user()->currentWorkspaceId())->findOrFail($search);
        $filters = $request->validate(LeadQuery::rules());

        $leads = LeadQuery::for($search, $filters)
            ->with(['contacts', 'sourceRecords:id,source', 'feedback'])
            ->paginate(50);

        return LeadResource::collection($leads);
    }

    public function show(Request $request, int $lead): LeadResource
    {
        return new LeadResource($this->find($request, $lead)->load(['contacts', 'sourceRecords:id,source', 'feedback']));
    }

    /**
     * Write an opener for this lead: the template version now, or queue the AI version (spec §19 Phase 3).
     */
    public function icebreaker(Request $request, int $lead): JsonResponse
    {
        $b = $this->find($request, $lead);
        $data = $request->validate(['mode' => ['required', Rule::in(['template', 'ai'])]]);
        $search = Search::inWorkspace($b->workspace_id)
            ->whereIn('id', DB::table('search_business')->where('business_id', $b->id)->select('search_id'))->latest('id')->first();
        if ($data['mode'] === 'ai') {
            $mode = strtolower((string) env('LLM_MODE', 'off'));
            $ready = ($mode === 'api' && (filled(env('GROQ_API_KEY')) || filled(env('GEMINI_API_KEY')))) || ($mode === 'local' && filled(env('LOCAL_LLM_URL')));
            abort_unless($ready, 422, 'AI is off. Add a free Groq or Gemini key (or a local model) to use it; the template opener always works.');
            DB::table('worker_jobs')->insert([
                'workspace_id' => $b->workspace_id, 'search_id' => $search?->id, 'type' => 'ai.icebreaker',
                'payload' => json_encode(['business_id' => $b->id, 'search_id' => $search?->id]), 'created_at' => now(), 'updated_at' => now(),
            ]);

            return response()->json(['data' => ['status' => 'queued']], 202);
        }
        $text = Icebreaker::template($b, $search?->params['profile'] ?? null);
        $b->forceFill(['icebreaker' => ['text' => $text, 'source' => 'template', 'at' => now()->toIso8601String()]])->save();

        return response()->json(['data' => $b->icebreaker]);
    }

    /**
     * Maps Full mode (spec §5.1): queue one polite place-page visit per selected Google lead. At most one
     * request per lead per hour (idempotency key), so repeated clicks never multiply Google traffic.
     */
    public function fullDetails(Request $request): JsonResponse
    {
        $data = $request->validate(['ids' => ['required', 'array', 'min:1', 'max:200'], 'ids.*' => ['integer']]);
        $workspaceId = $request->user()->currentWorkspaceId();
        $leads = Business::inWorkspace($workspaceId)->whereIn('id', $data['ids'])
            ->where('status', '<>', 'suppressed')->whereNotNull('google_place_id')
            ->get(['id']);
        $hour = now()->format('YmdH');
        $queued = 0;
        foreach ($leads as $lead) {
            $searchId = DB::table('search_business')->where('business_id', $lead->id)->max('search_id');
            $queued += DB::table('worker_jobs')->insertOrIgnore([
                'workspace_id' => $workspaceId,
                'search_id' => $searchId,
                'type' => 'maps.place',
                'payload' => json_encode(['search_id' => $searchId, 'business_id' => $lead->id]),
                'priority' => 120,
                'idempotency_key' => "place:{$lead->id}:{$hour}",
                'created_at' => now(),
                'updated_at' => now(),
            ]);
        }

        return response()->json(['data' => ['queued' => $queued, 'skipped' => count($data['ids']) - $queued]], 202);
    }

    public function update(Request $request, int $lead): LeadResource
    {
        $data = $request->validate(['status' => ['required', Rule::in(array_diff(Business::STATUSES, ['suppressed']))]]);
        $business = $this->find($request, $lead);
        $business->forceFill(['status' => $data['status']])->save();

        return new LeadResource($business->load(['contacts', 'sourceRecords:id,source']));
    }

    public function suppress(Request $request, int $lead): JsonResponse
    {
        $data = $request->validate(['reason' => ['nullable', 'string', 'max:200']]);
        $business = $this->find($request, $lead);

        DB::transaction(function () use ($business, $request, $data) {
            Suppression::suppress($business, $request->user()->id, $data['reason'] ?? null);
            $business->forceFill(['status' => 'suppressed'])->save();
        });

        return response()->json(['data' => ['id' => $business->id, 'status' => 'suppressed']]);
    }

    /** Right-to-erasure: delete the lead, keep only hashes so it is never re-imported (spec §15). */
    public function destroy(Request $request, int $lead): Response
    {
        $business = $this->find($request, $lead);

        DB::transaction(function () use ($business, $request) {
            Suppression::suppress($business, $request->user()->id, 'deleted');
            $business->delete();
        });

        return response()->noContent();
    }

    private function find(Request $request, int $id): Business
    {
        return Business::inWorkspace($request->user()->currentWorkspaceId())->findOrFail($id);
    }
}
