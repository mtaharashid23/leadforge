<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Builder;
use Illuminate\Database\Eloquent\Model;

/** A destination for leads (webhook, Google Sheets, HubSpot, Pipedrive, Instantly). Secrets are encrypted. */
class Integration extends Model
{
    protected $guarded = ['*'];

    protected $hidden = ['config'];

    protected function casts(): array
    {
        return ['config' => 'encrypted:array', 'active' => 'boolean', 'last_used_at' => 'datetime'];
    }

    public function scopeInWorkspace(Builder $query, int $workspaceId): Builder
    {
        return $query->where('integrations.workspace_id', $workspaceId);
    }
}
