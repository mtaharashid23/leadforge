<?php

namespace App\Http\Controllers\Api\V1;

use App\Http\Controllers\Controller;
use App\Models\Business;
use App\Support\Suppression;
use Illuminate\Database\Eloquent\Builder;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;

/**
 * Kanban pipeline across all searches (spec §19 Phase 3). Shortlist = leads you marked Keep that are
 * still "new"; the other columns are the lead status. Moving a card uses PATCH /leads/{id}.
 */
class PipelineController extends Controller
{
    public const COLUMNS = ['shortlist', 'contacted', 'replied', 'won', 'lost'];

    private const PER_COLUMN = 60;

    public function __invoke(Request $request): JsonResponse
    {
        $workspaceId = $request->user()->currentWorkspaceId();
        $f = $request->validate([
            'search_id' => ['sometimes', 'nullable', 'integer'],
            'q' => ['sometimes', 'nullable', 'string', 'max:100'],
        ]);

        $base = function () use ($workspaceId, $f): Builder {
            $q = Business::query()->inWorkspace($workspaceId);
            Suppression::excludeFrom($q);
            if (! empty($f['search_id'])) {
                $q->whereIn('businesses.id', fn ($s) => $s->select('business_id')->from('search_business')->where('search_id', $f['search_id']));
            }
            if (! empty($f['q'])) {
                $term = '%'.addcslashes(mb_strtolower($f['q']), '%_\\').'%';
                $q->whereRaw('lower(businesses.name) LIKE ?', [$term]);
            }

            return $q;
        };
        $kept = fn ($s) => $s->select('business_id')->from('lead_feedback')->where('workspace_id', $workspaceId)->where('label', 'keep');

        $columns = [];
        $counts = [];
        foreach (self::COLUMNS as $col) {
            $q = $base();
            if ($col === 'shortlist') {
                $q->where('businesses.status', 'new')->whereIn('businesses.id', $kept);
            } else {
                $q->where('businesses.status', $col);
            }
            $counts[$col] = (clone $q)->count();
            $columns[$col] = $q->orderByDesc('businesses.score')->orderBy('businesses.id')->limit(self::PER_COLUMN)
                ->get(['businesses.id', 'businesses.name', 'businesses.primary_category', 'businesses.phone_e164', 'businesses.email',
                    'businesses.email_verdict', 'businesses.score', 'businesses.tier', 'businesses.status', 'businesses.domain', 'businesses.updated_at'])
                ->map(fn (Business $b) => [
                    'id' => $b->id, 'name' => $b->name, 'category' => $b->primary_category, 'phone' => $b->phone_e164, 'email' => $b->email,
                    'email_verdict' => $b->email_verdict, 'score' => $b->score, 'tier' => $b->tier, 'status' => $b->status, 'domain' => $b->domain,
                ])->values();
        }

        return response()->json(['data' => ['columns' => $columns, 'counts' => $counts, 'per_column' => self::PER_COLUMN]]);
    }
}
