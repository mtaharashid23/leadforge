<?php

namespace App\Queries;

use App\Models\Business;
use App\Support\Suppression;
use Illuminate\Database\Eloquent\Builder;

/**
 * One pipeline column across all searches (spec §19 Phase 3): shortlist = leads marked Keep that are still
 * "new"; the other columns are the lead status. Shared by the Pipeline page and the MCP pipeline_summary tool.
 */
final class PipelineQuery
{
    /** @param array{search_id?: int|null, q?: string|null} $f */
    public static function column(int $workspaceId, string $column, array $f = []): Builder
    {
        $q = Business::query()->inWorkspace($workspaceId);
        Suppression::excludeFrom($q);
        if (! empty($f['search_id'])) {
            $q->whereIn('businesses.id', fn ($s) => $s->select('business_id')->from('search_business')->where('search_id', $f['search_id']));
        }
        if (! empty($f['q'])) {
            $term = '%'.addcslashes(mb_strtolower($f['q']), '%_\\').'%';
            $q->whereRaw('lower(businesses.name) LIKE ?', [$term]);
        }
        if ($column === 'shortlist') {
            $kept = fn ($s) => $s->select('business_id')->from('lead_feedback')->where('workspace_id', $workspaceId)->where('label', 'keep');

            return $q->where('businesses.status', 'new')->whereIn('businesses.id', $kept);
        }

        return $q->where('businesses.status', $column);
    }
}
