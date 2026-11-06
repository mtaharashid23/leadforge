<?php

namespace App\Support;

use App\Models\Business;

/**
 * A short, honest opener built from what LeadForge actually found about the business (spec §19 Phase 3).
 * No AI needed; every claim in it comes from the lead's own data. The AI version (worker job ai.icebreaker)
 * replaces it when a free provider is configured.
 */
final class Icebreaker
{
    private const ISSUE = [
        'no_viewport' => "isn't easy to use on a phone",
        'slow' => 'takes a while to load',
        'stale_copyright' => 'looks like it has not been updated in a while',
        'no_https' => 'is not on HTTPS, so browsers mark it "Not secure"',
        'ssl_invalid' => 'shows a certificate warning',
        'ssl_expiring' => 'has an SSL certificate about to expire',
        'no_analytics' => "doesn't seem to track visitors yet",
        'no_meta_description' => 'has no description in Google results',
    ];

    /** @param array<string, mixed>|null $profile the search's profile snapshot (offer, name) */
    public static function template(Business $b, ?array $profile = null): string
    {
        $name = trim(preg_replace('/\s*[|\-–(].*$/u', '', $b->name)) ?: $b->name; // "Rehan Dental | Root Canal…" -> "Rehan Dental"
        $rating = $b->rating ? " ({$b->rating}★ on Google)" : '';
        $offer = trim((string) ($profile['offer'] ?? ''));
        $audit = $b->site_audit ?? [];
        $issues = array_values(array_intersect(array_keys(self::ISSUE), $audit['issues'] ?? []));
        $hasBooking = collect($b->tech ?? [])->contains(fn ($t) => ($t['category'] ?? '') === 'booking');

        if (! $b->website && $b->enrich_note === 'no website') {
            $hook = "I came across {$name}{$rating} on Google Maps but couldn't find a website for you.";
        } elseif ($issues) {
            $hook = "I had a look at {$name}'s website and noticed it ".self::ISSUE[$issues[0]].'.';
        } elseif ($b->website && ! $hasBooking && ! empty($audit) && str_contains(mb_strtolower((string) $offer), 'book')) {
            $hook = "I noticed customers can't book with {$name} online yet.";
        } else {
            $hook = "I came across {$name}{$rating} while looking at ".($b->primary_category ? mb_strtolower($b->primary_category).'s' : 'businesses').' nearby.';
        }
        $pitch = $offer !== '' ? "We help businesses like yours with ".lcfirst($offer).'. Would a quick chat this week be useful?' : 'Would a quick chat this week be useful?';

        return "Hi {$name} team, {$hook} {$pitch}";
    }
}
