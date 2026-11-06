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
            ])->values()),
            'sources' => $this->whenLoaded('sourceRecords', fn () => $this->sourceRecords->pluck('source')->unique()->values()),
            'provenance' => $this->when($request->routeIs('leads.show'), $this->provenance),
            'first_seen_at' => $this->first_seen_at?->toIso8601String(),
            'last_seen_at' => $this->last_seen_at?->toIso8601String(),
        ];
    }
}
