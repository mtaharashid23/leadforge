<?php

namespace App\Queries;

use App\Models\Business;
use App\Models\Search;
use App\Support\Suppression;
use Illuminate\Database\Eloquent\Builder;

/** Filtered + sorted leads of one search; shared by the leads table and exports. */
final class LeadQuery
{
    public const SORTS = ['score', '-score', 'name', '-name', 'rating', '-rating', 'review_count', '-review_count'];

    /** @param array<string, mixed> $f validated filters */
    public static function for(Search $search, array $f): Builder
    {
        $q = Business::query()
            ->inWorkspace($search->workspace_id)
            ->whereIn('businesses.id', fn ($s) => $s->select('business_id')->from('search_business')->where('search_id', $search->id));

        if (empty($f['include_suppressed'])) {
            Suppression::excludeFrom($q);
        }
        if (! empty($f['has_email'])) {
            $q->whereExists(fn ($s) => $s->from('business_contacts')->whereColumn('business_id', 'businesses.id')->where('kind', 'email'));
        }
        if (! empty($f['has_phone'])) {
            $q->whereNotNull('businesses.phone_e164');
        }
        if (! empty($f['has_website'])) {
            $q->whereNotNull('businesses.website');
        }
        if (! empty($f['has_whatsapp'])) {
            $q->whereExists(fn ($s) => $s->from('business_contacts')->whereColumn('business_id', 'businesses.id')->where('kind', 'whatsapp'));
        }
        if (isset($f['min_rating'])) {
            $q->where('businesses.rating', '>=', $f['min_rating']);
        }
        if (! empty($f['q'])) {
            $term = '%'.addcslashes(mb_strtolower($f['q']), '%_\\').'%';
            $q->where(fn ($w) => $w->whereRaw('lower(businesses.name) LIKE ?', [$term])
                ->orWhereRaw('lower(coalesce(businesses.address, \'\')) LIKE ?', [$term]));
        }

        $sort = $f['sort'] ?? '-score';
        $dir = str_starts_with($sort, '-') ? 'desc' : 'asc';
        $col = ltrim($sort, '-');

        return $q->orderByRaw("businesses.{$col} {$dir} NULLS LAST")->orderBy('businesses.id');
    }

    /** @return array<string, mixed> validation rules for the filter query string */
    public static function rules(): array
    {
        return [
            'has_email' => ['sometimes', 'boolean'],
            'has_phone' => ['sometimes', 'boolean'],
            'has_website' => ['sometimes', 'boolean'],
            'has_whatsapp' => ['sometimes', 'boolean'],
            'include_suppressed' => ['sometimes', 'boolean'],
            'min_rating' => ['sometimes', 'numeric', 'min:0', 'max:5'],
            'q' => ['sometimes', 'string', 'max:100'],
            'sort' => ['sometimes', 'in:'.implode(',', self::SORTS)],
        ];
    }
}
