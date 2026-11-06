<?php

namespace App\Exports;

use App\Models\Business;
use App\Support\Suppression;

/** One lead as sent to an integration. Suppressed emails/phones never leave, same as CSV export. */
final class LeadPayload
{
    /** @return array<string, mixed> */
    public static function from(Business $b): array
    {
        $contacts = $b->contacts ?? collect();
        $blockedEmails = Suppression::suppressedValues($b->workspace_id, 'email', $contacts->where('kind', 'email')->pluck('value'));
        $blockedPhones = Suppression::suppressedValues($b->workspace_id, 'phone', $contacts->whereIn('kind', ['phone', 'whatsapp'])->pluck('value'));
        $email = $b->email && ! isset($blockedEmails[$b->email]) ? $b->email : null;
        $phone = $b->phone_e164 && ! isset($blockedPhones[$b->phone_e164]) ? $b->phone_e164 : null;
        $social = fn (string $label) => $contacts->first(fn ($c) => $c->kind === 'social' && $c->label === $label)?->value;

        return [
            'id' => $b->id, 'name' => $b->name, 'category' => $b->primary_category, 'address' => $b->address,
            'lat' => $b->lat, 'lng' => $b->lng, 'website' => $b->website, 'domain' => $b->domain,
            'email' => $email, 'email_verdict' => $email ? $b->email_verdict : null,
            'phone' => $phone, 'phone_verdict' => $phone ? $b->phone_verdict : null,
            'whatsapp' => $contacts->first(fn ($c) => $c->kind === 'whatsapp' && ! isset($blockedPhones[$c->value]))?->value,
            'facebook' => $social('facebook'), 'instagram' => $social('instagram'), 'linkedin' => $social('linkedin'),
            'rating' => $b->rating, 'score' => $b->score, 'tier' => $b->tier, 'status' => $b->status,
            'sources' => $b->relationLoaded('sourceRecords') ? $b->sourceRecords->pluck('source')->unique()->values()->all() : [],
            'icebreaker' => $b->icebreaker['text'] ?? null,
        ];
    }
}
