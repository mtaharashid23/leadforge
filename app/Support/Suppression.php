<?php

namespace App\Support;

use App\Models\Business;
use App\Models\SuppressionEntry;
use Illuminate\Database\Eloquent\Builder;

/**
 * Do-not-contact list (spec §15). Values are normalised to lower(trim()) and stored as SHA-256,
 * which Postgres can compute too, so filtering happens in SQL without keeping the raw values.
 */
final class Suppression
{
    public static function hash(string $value): string
    {
        return hash('sha256', mb_strtolower(trim($value)));
    }

    /**
     * Every identifier we hold for the business: primary fields, every contact email/phone/WhatsApp,
     * and its source listing ids.
     *
     * @return list<array{0: string, 1: string}> [kind, raw value]
     */
    public static function identifiers(Business $b): array
    {
        $ids = [['domain', $b->domain], ['email', $b->email], ['phone', $b->phone_e164]];
        foreach ($b->contacts()->whereIn('kind', ['email', 'phone', 'whatsapp'])->get(['kind', 'value']) as $c) {
            $ids[] = [$c->kind === 'email' ? 'email' : 'phone', $c->value];
        }
        if ($b->google_data_id) {
            $ids[] = ['source', 'google_maps:'.$b->google_data_id];
        }
        if ($b->osm_id) {
            $ids[] = ['source', 'osm:'.$b->osm_id];
        }

        return array_values(array_unique(array_filter($ids, fn ($p) => filled($p[1])), SORT_REGULAR));
    }

    /** @param iterable<string> $values @return array<string, true> set of suppressed raw values */
    public static function suppressedValues(int $workspaceId, string $kind, iterable $values): array
    {
        $byHash = [];
        foreach ($values as $v) {
            if (filled($v)) {
                $byHash[self::hash($v)] = $v;
            }
        }
        if (! $byHash) {
            return [];
        }
        $hits = SuppressionEntry::where('workspace_id', $workspaceId)->where('kind', $kind)
            ->whereIn('value_hash', array_keys($byHash))->pluck('value_hash');

        return $hits->mapWithKeys(fn ($h) => [$byHash[$h] => true])->all();
    }

    public static function suppress(Business $b, ?int $userId, ?string $reason): int
    {
        $count = 0;
        foreach (self::identifiers($b) as [$kind, $value]) {
            $key = ['workspace_id' => $b->workspace_id, 'kind' => $kind, 'value_hash' => self::hash($value)];
            if (! SuppressionEntry::where($key)->exists()) {
                (new SuppressionEntry)->forceFill($key + ['reason' => $reason, 'user_id' => $userId])->save();
                $count++;
            }
        }

        return $count;
    }

    /** Excludes leads marked suppressed or matching a suppressed domain/email/phone. */
    public static function excludeFrom(Builder $query): Builder
    {
        $match = static fn (string $kind, string $column) => "EXISTS (SELECT 1 FROM suppression_entries s
            WHERE s.workspace_id = businesses.workspace_id AND s.kind = '{$kind}'
              AND s.value_hash = encode(sha256(convert_to(lower(trim(businesses.{$column})), 'UTF8')), 'hex'))";

        return $query
            ->where('businesses.status', '!=', 'suppressed')
            ->whereRaw('NOT ('.implode(' OR ', [
                "(businesses.domain IS NOT NULL AND {$match('domain', 'domain')})",
                "(businesses.email IS NOT NULL AND {$match('email', 'email')})",
                "(businesses.phone_e164 IS NOT NULL AND {$match('phone', 'phone_e164')})",
            ]).')');
    }
}
