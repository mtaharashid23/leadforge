<?php

namespace App\Support;

use Illuminate\Support\Facades\Cache;
use Illuminate\Support\Facades\Http;

/**
 * Place-name search shared by the area picker and the MCP start_search tool. Keyless chain (pattern from
 * gods-eye-view, MIT):
 *   1. Nominatim limited to the chosen country (public instance: identify ourselves, ~1 req/s);
 *   2. Photon (komoot, fair use) biased towards the map centre — used when Nominatim fails or finds nothing;
 *   3. Nominatim worldwide, when a country filter found nothing.
 * Hits are cached 30 days, answered misses 24 h, upstream failures never (so a blip is not remembered as "no such place").
 */
final class Geocoder
{
    private const UA = 'LeadForge/0.1 (+self-hosted lead research)';

    /**
     * @param  array{0: float, 1: float}|null  $bias
     * @return list<array{label: string, lat: float, lng: float, country: string, scope: string}>
     */
    public function search(string $q, ?string $country = null, ?array $bias = null): array
    {
        $q = trim($q);
        $country = $country !== null ? strtolower($country) : null;
        $key = 'geocode:v3:'.md5(mb_strtolower($q).'|'.$country);

        if (($cached = Cache::get($key)) !== null) {
            return $cached;
        }

        $answered = false;
        $results = [];
        foreach ([
            fn () => $this->nominatim($q, $country),
            fn () => $this->photon($q, $bias, $country),
            fn () => $country !== null ? $this->nominatim($q, null) : null, // null = skipped, not an answer
        ] as $step) {
            $found = $step();
            if ($found !== null) {
                $answered = true;
                if ($found !== []) {
                    $results = $found;
                    break;
                }
            }
        }

        if ($answered) {
            Cache::put($key, $results, $results ? now()->addDays(30) : now()->addDay());
        }

        return $results;
    }

    /**
     * How big the place is: a whole country or state/province makes a meaningless search centre (the middle
     * of the US is rural Kansas), so the form asks for a city or neighbourhood instead.
     */
    private static function scope(?string $type, ?int $rank): string
    {
        $type = strtolower((string) $type);
        if ($type === 'country' || ($rank !== null && $rank <= 4)) {
            return 'country';
        }
        if (in_array($type, ['state', 'province', 'region', 'state_district'], true) || ($rank !== null && $rank <= 8)) {
            return 'region';
        }

        return 'local';
    }

    /** @return list<array>|null null = upstream failed (not "no results") */
    private function nominatim(string $q, ?string $country): ?array
    {
        $params = ['q' => $q, 'format' => 'jsonv2', 'limit' => 6, 'addressdetails' => 1];
        if ($country !== null) {
            $params['countrycodes'] = $country;
        }
        try {
            $res = Http::withHeaders(['User-Agent' => self::UA, 'Accept-Language' => 'en'])->timeout(8)
                ->get('https://nominatim.openstreetmap.org/search', $params);
        } catch (\Throwable) {
            return null;
        }
        if (! $res->successful() || ! is_array($res->json())) {
            return null;
        }

        return collect($res->json())->map(fn ($r) => [
            'label' => $r['display_name'],
            'lat' => (float) $r['lat'],
            'lng' => (float) $r['lon'],
            'country' => strtoupper($r['address']['country_code'] ?? ''),
            'scope' => self::scope($r['addresstype'] ?? null, isset($r['place_rank']) ? (int) $r['place_rank'] : null),
        ])->values()->all();
    }

    /** @return list<array>|null */
    private function photon(string $q, ?array $bias, ?string $country): ?array
    {
        $params = ['q' => $q, 'limit' => 8, 'lang' => 'en'];
        if ($bias) {
            [$params['lat'], $params['lon']] = $bias; // a soft preference, not a hard filter
        }
        try {
            $res = Http::withHeaders(['User-Agent' => self::UA])->timeout(6)->get('https://photon.komoot.io/api/', $params);
        } catch (\Throwable) {
            return null;
        }
        if (! $res->successful() || ! is_array($res->json('features'))) {
            return null;
        }

        $rows = collect($res->json('features'))->map(function ($f) {
            $p = $f['properties'] ?? [];
            $parts = array_values(array_unique(array_filter([$p['name'] ?? null, $p['district'] ?? null, $p['city'] ?? null, $p['state'] ?? null, $p['country'] ?? null])));

            return [
                'label' => implode(', ', $parts),
                'lat' => (float) ($f['geometry']['coordinates'][1] ?? 0),
                'lng' => (float) ($f['geometry']['coordinates'][0] ?? 0),
                'country' => strtoupper($p['countrycode'] ?? ''),
                'scope' => self::scope($p['type'] ?? null, null),
            ];
        })->filter(fn ($r) => $r['label'] !== '');

        if ($country !== null && $rows->contains('country', strtoupper($country))) {
            $rows = $rows->where('country', strtoupper($country));
        }

        return $rows->take(6)->values()->all();
    }
}
