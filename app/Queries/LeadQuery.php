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

    public const TIERS = ['strong', 'promising', 'plausible', 'low'];

    /** Website platforms the tech detector names (Shopify footprint, spec §4.2), query value => detector name. */
    public const PLATFORMS = ['shopify' => 'Shopify', 'woocommerce' => 'WooCommerce', 'wordpress' => 'WordPress', 'wix' => 'Wix'];

    /** Email verdicts we treat as "send-worthy" (spec §8). */
    public const DELIVERABLE = ['valid', 'valid_soft', 'likely_valid'];

    /** @param array<string, mixed> $f validated filters */
    public static function for(Search $search, array $f): Builder
    {
        $q = Business::query()
            ->inWorkspace($search->workspace_id)
            ->whereIn('businesses.id', fn ($s) => $s->select('business_id')->from('search_business')->where('search_id', $search->id));

        return self::filtered($q, $f, $search->id);
    }

    /** Every lead of a workspace (MCP find_leads without a search); "new only" needs a search, so it is ignored. */
    public static function forWorkspace(int $workspaceId, array $f): Builder
    {
        $q = Business::query()->inWorkspace($workspaceId);
        if (! empty($f['status'])) {
            $q->whereIn('businesses.status', (array) $f['status']);
        }

        return self::filtered($q, $f, null);
    }

    private static function filtered(Builder $q, array $f, ?int $searchId): Builder
    {
        if (empty($f['include_suppressed'])) {
            Suppression::excludeFrom($q);
        }
        if (! empty($f['new_only']) && $searchId !== null) {
            // First seen in this run (scheduled re-runs: "what is new since last time").
            $q->whereIn('businesses.id', fn ($s) => $s->select('business_id')->from('search_business')
                ->where('search_id', $searchId)->where('is_new', true));
        }
        if (! empty($f['has_email'])) {
            // A published email that did not fail verification; guessed role addresses do not count.
            $q->whereExists(fn ($s) => $s->from('business_contacts')->whereColumn('business_id', 'businesses.id')
                ->where('kind', 'email')->where('origin', 'published')
                ->where(fn ($v) => $v->whereNull('verdict')->orWhere('verdict', '<>', 'invalid')));
        }
        if (! empty($f['deliverable_email'])) {
            $q->whereIn('businesses.email_verdict', self::DELIVERABLE);
        }
        if (! empty($f['verified_phone'])) {
            $q->where('businesses.phone_verdict', 'verified');
        }
        if (! empty($f['tier'])) {
            $q->whereIn('businesses.tier', (array) $f['tier']);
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
        if (! empty($f['platform'])) {
            $q->whereRaw('businesses.tech @> ?::jsonb', [json_encode([['name' => self::PLATFORMS[$f['platform']]]])]);
        }
        if (! empty($f['signal'])) {
            $q->whereExists(fn ($s) => $s->from('business_signals')->whereColumn('business_id', 'businesses.id')
                ->when($f['signal'] !== 'any', fn ($k) => $k->where('kind', $f['signal'])));
        }
        if (isset($f['min_rating'])) {
            $q->where('businesses.rating', '>=', $f['min_rating']);
        }
        if (! empty($f['q'])) {
            $term = '%'.addcslashes(mb_strtolower($f['q']), '%_\\').'%';
            // name, address or category ("uniform" finds "GM Chowdri and Sons", filed as Uniform store)
            $q->where(fn ($w) => $w->whereRaw('lower(businesses.name) LIKE ?', [$term])
                ->orWhereRaw('lower(coalesce(businesses.address, \'\')) LIKE ?', [$term])
                ->orWhereRaw('lower(coalesce(businesses.primary_category, \'\')) LIKE ?', [$term])
                ->orWhereRaw('lower(businesses.categories::text) LIKE ?', [$term]));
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
            'deliverable_email' => ['sometimes', 'boolean'],
            'new_only' => ['sometimes', 'boolean'],
            'verified_phone' => ['sometimes', 'boolean'],
            'tier' => ['sometimes', 'array'],
            'tier.*' => ['string', 'in:'.implode(',', self::TIERS)],
            'include_suppressed' => ['sometimes', 'boolean'],
            'min_rating' => ['sometimes', 'numeric', 'min:0', 'max:5'],
            'platform' => ['sometimes', 'string', 'in:'.implode(',', array_keys(self::PLATFORMS))],
            'signal' => ['sometimes', 'string', 'in:any,'.implode(',', \App\Models\BusinessSignal::KINDS)],
            'q' => ['sometimes', 'string', 'max:100'],
            'sort' => ['sometimes', 'in:'.implode(',', self::SORTS)],
        ];
    }
}
