<?php

namespace App\Mcp;

use App\Models\Business;
use App\Models\Search;
use Illuminate\Support\Facades\DB;

/** Compact, AI-friendly shapes for leads and searches; every lead carries a link back into LeadForge. */
final class LeadPresenter
{
    public static function search(Search $s): array
    {
        $p = $s->params ?? [];
        $progress = $s->progress ?? [];

        return [
            'id' => $s->id,
            'keywords' => $p['keywords'] ?? [],
            'place' => $p['place_label'] ?? null,
            'radius_km' => $p['radius_km'] ?? null,
            'sources' => $p['sources'] ?? [],
            'status' => $s->status,
            'found' => $progress['found'] ?? null,
            'with_email' => $progress['with_email'] ?? null,
            'progress' => $progress['message'] ?? null,
            'created_at' => $s->created_at?->toIso8601String(),
            'url' => url("/searches/{$s->id}"),
        ];
    }

    public static function row(Business $b, ?int $searchId = null): array
    {
        return [
            'id' => $b->id,
            'name' => $b->name,
            'category' => $b->primary_category,
            'score' => $b->score,
            'tier' => $b->tier,
            'status' => $b->status,
            'phone' => $b->phone_e164,
            'email' => $b->email,
            'email_verdict' => $b->email_verdict,
            'website' => $b->website,
            'address' => $b->address,
            'rating' => $b->rating !== null ? (float) $b->rating : null,
            'review_count' => $b->review_count,
            'signals' => $b->relationLoaded('signals') ? $b->signals->pluck('kind')->unique()->values()->all() : [],
            'url' => self::url($b, $searchId),
        ];
    }

    public static function detail(Business $b): array
    {
        $reg = $b->registration;

        return [
            ...self::row($b),
            'score_breakdown' => collect($b->score_breakdown['dims'] ?? [])->map(fn ($v, $dim) => [
                'value_of_5' => $v, 'reason' => $b->score_breakdown['reasons'][$dim] ?? null,
            ])->all(),
            'contacts' => $b->contacts->map(fn ($c) => [
                'kind' => $c->kind, 'value' => $c->value, 'source' => $c->source, 'source_url' => $c->source_url,
                'origin' => $c->origin, 'verdict' => $c->verdict,
            ])->values()->all(),
            'signals' => $b->signals->map(fn ($s) => [
                'kind' => $s->kind, 'summary' => $s->summary, 'observed_at' => $s->observed_at?->toIso8601String(),
                'evidence_url' => $s->evidence_url,
            ])->values()->all(),
            'company_registry' => $reg && in_array($reg->outcome, ['matched', 'dissolved'], true) ? [
                'outcome' => $reg->outcome, 'legal_name' => $reg->legal_name, 'company_number' => $reg->company_number,
                'status' => $reg->company_status, 'incorporated_on' => $reg->incorporated_on?->toDateString(),
                'ceased_on' => $reg->ceased_on?->toDateString(), 'industry' => collect($reg->sic_codes ?? [])->pluck('label')->filter()->values()->all(),
                'match' => $reg->match_reason, 'source_url' => $reg->source_url,
            ] : null,
            'tech' => collect($b->tech ?? [])->pluck('name')->values()->all(),
            'sources' => $b->sourceRecords->pluck('source')->unique()->values()->all(),
            'icebreaker' => $b->icebreaker['text'] ?? null,
            'first_seen_at' => $b->first_seen_at?->toIso8601String(),
        ];
    }

    /** The lead opened in its newest search (or the pipeline when it belongs to none). */
    private static function url(Business $b, ?int $searchId): string
    {
        $sid = $searchId ?? DB::table('search_business')->where('business_id', $b->id)->max('search_id');

        return $sid ? url("/searches/{$sid}?lead={$b->id}") : url('/pipeline');
    }
}
