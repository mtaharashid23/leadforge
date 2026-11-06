<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Builder;
use Illuminate\Database\Eloquent\Model;

/** What the user sells and who buys it (spec §6). Copied into a search's params when the search starts. */
class NicheProfile extends Model
{
    protected $guarded = ['*'];

    protected function casts(): array
    {
        return [
            'keywords' => 'array',
            'synonyms' => 'array',
            'exclusions' => 'array',
            'need_signals' => 'array',
            'is_preset' => 'boolean',
            'suggestions' => 'array',
        ];
    }

    public function scopeInWorkspace(Builder $query, int $workspaceId): Builder
    {
        return $query->where('niche_profiles.workspace_id', $workspaceId);
    }

    /** The copy stored in a search, read by the workers. */
    public function snapshot(): array
    {
        return [
            'id' => $this->id, 'name' => $this->name, 'offer' => $this->offer, 'ideal_customer' => $this->ideal_customer,
            'version' => $this->version,
            'synonyms' => $this->synonyms ?? [], 'exclusions' => $this->exclusions ?? [], 'need_signals' => $this->need_signals ?? [],
        ];
    }
}
