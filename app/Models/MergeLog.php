<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Builder;
use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;

/** One merge (auto or manual) with the snapshot needed to undo it. Written by workers. */
class MergeLog extends Model
{
    protected $table = 'merge_log';

    public $timestamps = false;

    protected $guarded = ['*'];

    protected function casts(): array
    {
        return ['snapshot' => 'array', 'score' => 'float', 'created_at' => 'datetime', 'undone_at' => 'datetime'];
    }

    public function scopeInWorkspace(Builder $query, int $workspaceId): Builder
    {
        return $query->where('merge_log.workspace_id', $workspaceId);
    }

    public function survivor(): BelongsTo
    {
        return $this->belongsTo(Business::class, 'survivor_id');
    }
}
