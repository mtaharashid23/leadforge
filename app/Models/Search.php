<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Builder;
use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\HasMany;

/**
 * Nothing is mass-assignable: workspace_id/user_id are tenant boundaries and status/progress
 * are owned by the workers. Create through App\Actions\CreateSearch.
 */
class Search extends Model
{
    public const TERMINAL = ['done', 'failed', 'cancelled'];

    protected $guarded = ['*'];

    protected function casts(): array
    {
        return [
            'params' => 'array',
            'progress' => 'array',
            'started_at' => 'datetime',
            'finished_at' => 'datetime',
            'viewed_at' => 'datetime',
        ];
    }

    public function scopeInWorkspace(Builder $query, int $workspaceId): Builder
    {
        return $query->where('workspace_id', $workspaceId);
    }

    public function isTerminal(): bool
    {
        return in_array($this->status, self::TERMINAL, true);
    }

    public function jobs(): HasMany
    {
        return $this->hasMany(WorkerJob::class);
    }
}
