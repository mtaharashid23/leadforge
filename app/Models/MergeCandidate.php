<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Builder;
use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;

/** A possible duplicate pair found by the fuzzy resolver (spec §9). Written by workers; decided in the review queue. */
class MergeCandidate extends Model
{
    protected $guarded = ['*'];

    protected function casts(): array
    {
        return ['features' => 'array', 'score' => 'float', 'decided_at' => 'datetime'];
    }

    public function scopeInWorkspace(Builder $query, int $workspaceId): Builder
    {
        return $query->where('merge_candidates.workspace_id', $workspaceId);
    }

    public function businessA(): BelongsTo
    {
        return $this->belongsTo(Business::class, 'business_a_id');
    }

    public function businessB(): BelongsTo
    {
        return $this->belongsTo(Business::class, 'business_b_id');
    }
}
