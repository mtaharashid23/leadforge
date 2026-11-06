<?php

namespace App\Support;

/**
 * Built-in niche profiles (spec §6, §24): offer → who buys it. Copied into a workspace on first use and
 * editable there. Authors and active advertisers need Phase 4 sources, so they are not here yet.
 */
final class NichePresets
{
    /** Need signals the scorer understands (workers/leadforge/scoring/score.py). */
    public const NEED_SIGNALS = ['no_website', 'site_issues', 'no_analytics', 'no_booking', 'low_rating', 'no_social'];

    /** @return list<array<string, mixed>> */
    public static function all(): array
    {
        return [
            [
                'slug' => 'web-design', 'name' => 'Businesses needing a website',
                'offer' => 'Website design and redesign',
                'ideal_customer' => 'Local businesses with no website, or an old, slow or not mobile-friendly one.',
                'keywords' => ['restaurant', 'beauty salon', 'clinic'],
                'synonyms' => ['cafe', 'dentist', 'gym'],
                'exclusions' => [],
                'need_signals' => ['no_website', 'site_issues', 'no_analytics'],
            ],
            [
                'slug' => 'embroidery-digitizing', 'name' => 'Embroidery shops & uniform suppliers',
                'offer' => 'Embroidery digitizing, patches and vector art',
                'ideal_customer' => 'Embroidery and screen-printing shops, uniform and promotional-product suppliers, team-wear makers that outsource digitizing.',
                'keywords' => ['embroidery shop', 'screen printing', 'uniform supplier'],
                'synonyms' => ['custom embroidery', 'promotional products', 'patch maker', 't-shirt printing', 'workwear', 'team uniforms'],
                'exclusions' => ['sewing machine', 'fabric wholesale'],
                'need_signals' => [],
            ],
            [
                'slug' => 'local-services', 'name' => 'Local service businesses',
                'offer' => 'Local marketing and lead generation',
                'ideal_customer' => 'Trades and home services with weak online presence or low ratings.',
                'keywords' => ['plumber', 'electrician', 'cleaning service'],
                'synonyms' => ['ac repair', 'pest control', 'movers'],
                'exclusions' => [],
                'need_signals' => ['site_issues', 'no_analytics', 'low_rating', 'no_social'],
            ],
            [
                'slug' => 'restaurants', 'name' => 'Restaurants & cafés',
                'offer' => 'Online ordering, bookings and food marketing',
                'ideal_customer' => 'Restaurants and cafés without online booking or ordering.',
                'keywords' => ['restaurant', 'cafe'],
                'synonyms' => ['fast food', 'bakery', 'coffee shop'],
                'exclusions' => [],
                'need_signals' => ['no_website', 'no_booking', 'low_rating'],
            ],
            [
                'slug' => 'clinics', 'name' => 'Clinics & dentists',
                'offer' => 'Patient booking and clinic marketing',
                'ideal_customer' => 'Private clinics and dental practices without online booking.',
                'keywords' => ['dentist', 'dental clinic'],
                'synonyms' => ['orthodontist', 'dental surgeon', 'skin clinic'],
                'exclusions' => ['veterinary', 'hospital'],
                'need_signals' => ['no_website', 'no_booking', 'site_issues'],
            ],
            [
                'slug' => 'real-estate', 'name' => 'Real estate agencies',
                'offer' => 'Property marketing and CRM',
                'ideal_customer' => 'Brokerages and property dealers with weak websites or no tracking.',
                'keywords' => ['real estate agency'],
                'synonyms' => ['property dealer', 'estate agent', 'real estate broker'],
                'exclusions' => [],
                'need_signals' => ['site_issues', 'no_analytics'],
            ],
        ];
    }
}
