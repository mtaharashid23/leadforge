<?php

namespace App\Http\Controllers\Api\V1;

use App\Http\Controllers\Controller;
use App\Http\Resources\LeadResource;
use App\Models\Business;
use App\Models\Search;
use App\Queries\LeadQuery;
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
            ->with(['contacts', 'sourceRecords:id,source'])
            ->paginate(50);

        return LeadResource::collection($leads);
    }

    public function show(Request $request, int $lead): LeadResource
    {
        return new LeadResource($this->find($request, $lead)->load(['contacts', 'sourceRecords:id,source']));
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
