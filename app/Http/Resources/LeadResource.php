<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

/** @mixin \App\Models\Business */
class LeadResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => $this->id,
            'name' => $this->name,
            'category' => $this->primary_category,
            'categories' => $this->categories,
            'address' => $this->address,
            'lat' => $this->lat,
            'lng' => $this->lng,
            'phone' => $this->phone_e164,
            'website' => $this->website,
            'domain' => $this->domain,
            'email' => $this->email,
            'rating' => $this->rating,
            'review_count' => $this->review_count,
            'status' => $this->status,
            'score' => $this->score,
            'score_breakdown' => $this->score_breakdown,
            'tier' => $this->tier,
            'icebreaker' => $this->icebreaker,
            'feedback' => $this->whenLoaded('feedback', fn () => $this->feedback ? ['label' => $this->feedback->label, 'reasons' => $this->feedback->reasons] : null),
            'score_confidence' => $this->score_confidence,
            'email_verdict' => $this->email_verdict,
            'phone_verdict' => $this->phone_verdict,
            'tech' => $this->when($request->routeIs('leads.show'), fn () => $this->tech ?? []),
            'site_audit' => $this->when($request->routeIs('leads.show'), fn () => $this->site_audit ?: null),
            'hours' => $this->when($request->routeIs('leads.show'), fn () => $this->hours),
            'full_details_at' => $this->full_details_at?->toIso8601String(),
            'has_google_listing' => $this->google_place_id !== null,
            'enrich_status' => $this->enrich_status,
            'enrich_note' => $this->enrich_note,
            'has_whatsapp' => $this->whenLoaded('contacts', fn () => $this->contacts->contains('kind', 'whatsapp')),
            'maps_url' => $this->google_place_id
                ? 'https://www.google.com/maps/place/?q=place_id:'.$this->google_place_id
                : ($this->lat !== null ? "https://www.google.com/maps/search/?api=1&query={$this->lat},{$this->lng}" : null),
            'osm_url' => $this->osm_id ? 'https://www.openstreetmap.org/'.$this->osm_id : null,
            'contacts' => $this->whenLoaded('contacts', fn () => $this->contacts->map(fn ($c) => [
                'kind' => $c->kind, 'value' => $c->value, 'label' => $c->label,
                'source' => $c->source, 'source_url' => $c->source_url, 'checked_at' => $c->checked_at?->toIso8601String(),
                'origin' => $c->origin, 'seen_in' => $c->seen_in ?? [], 'verdict' => $c->verdict, 'confidence' => $c->confidence,
                'verdict_reason' => $c->verify_detail['reason'] ?? null, 'verified_at' => $c->verified_at?->toIso8601String(),
            ])->values()),
            'signal_kinds' => $this->whenLoaded('signals', fn () => $this->signals->pluck('kind')->unique()->values()),
            'signals' => $this->when($request->routeIs('leads.show') && $this->relationLoaded('signals'), fn () => $this->signals->map(fn ($s) => [
                'kind' => $s->kind, 'source' => $s->source, 'summary' => $s->summary, 'evidence_url' => $s->evidence_url,
                'observed_at' => $s->observed_at?->toIso8601String(), 'detected_at' => $s->detected_at?->toIso8601String(), 'data' => $s->data,
            ])->values()),
            'registration' => $this->when($request->routeIs('leads.show') && $this->relationLoaded('registration'), fn () => in_array($this->registration?->outcome, ['matched', 'dissolved'], true) ? [
                'outcome' => $this->registration->outcome, 'registry' => $this->registration->registry, 'company_number' => $this->registration->company_number,
                'legal_name' => $this->registration->legal_name, 'company_status' => $this->registration->company_status,
                'company_type' => $this->registration->company_type, 'incorporated_on' => $this->registration->incorporated_on?->toDateString(), 'ceased_on' => $this->registration->ceased_on?->toDateString(),
                'sic_codes' => $this->registration->sic_codes ?? [], 'registered_address' => $this->registration->registered_address,
                'match_reason' => $this->registration->match_reason, 'source_url' => $this->registration->source_url,
                'fetched_at' => $this->registration->fetched_at?->toIso8601String(),
            ] : null),
            'sources' => $this->whenLoaded('sourceRecords', fn () => $this->sourceRecords->pluck('source')->unique()->values()),
            'provenance' => $this->when($request->routeIs('leads.show'), $this->provenance),
            'first_seen_at' => $this->first_seen_at?->toIso8601String(),
            'last_seen_at' => $this->last_seen_at?->toIso8601String(),
        ];
    }
}
