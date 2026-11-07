<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Builder;
use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsToMany;
use Illuminate\Database\Eloquent\Relations\HasMany;
use Illuminate\Database\Eloquent\Relations\HasOne;

/** One deduplicated business (lead) in a workspace. Written by the workers; edited via LeadController. */
class Business extends Model
{
    public const STATUSES = ['new', 'contacted', 'replied', 'won', 'lost', 'suppressed'];

    protected $guarded = ['*'];

    protected $hidden = ['geog'];

    protected function casts(): array
    {
        return [
            'categories' => 'array',
            'score_breakdown' => 'array',
            'provenance' => 'array',
            'tech' => 'array',
            'site_audit' => 'array',
            'score_confidence' => 'float',
            'hours' => 'array',
            'icebreaker' => 'array',
            'full_details_at' => 'datetime',
            'rating' => 'float',
            'lat' => 'float',
            'lng' => 'float',
            'first_seen_at' => 'datetime',
            'last_seen_at' => 'datetime',
        ];
    }

    public function scopeInWorkspace(Builder $query, int $workspaceId): Builder
    {
        return $query->where('businesses.workspace_id', $workspaceId);
    }

    public function feedback(): HasOne
    {
        return $this->hasOne(LeadFeedback::class); // workspace_id is stamped from the business, so it always matches
    }

    public function contacts(): HasMany
    {
        return $this->hasMany(BusinessContact::class);
    }

    /** Public company registry entry (UK: Companies House), when one was looked up. */
    public function registration(): HasOne
    {
        return $this->hasOne(BusinessRegistration::class);
    }

    /** Newest first; undated last. */
    public function signals(): HasMany
    {
        return $this->hasMany(BusinessSignal::class)->orderByRaw('observed_at DESC NULLS LAST')->orderByDesc('id');
    }

    public function sourceRecords(): BelongsToMany
    {
        return $this->belongsToMany(SourceRecord::class, 'business_sources');
    }

    public function searches(): BelongsToMany
    {
        return $this->belongsToMany(Search::class, 'search_business');
    }
}
