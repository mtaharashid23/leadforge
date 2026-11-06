<?php

namespace App\Exports;

use App\Models\Integration;
use Illuminate\Http\Client\ConnectionException;
use Illuminate\Support\Facades\Http;
use InvalidArgumentException;

/**
 * Sends leads to a user's own tool (spec §19 Phase 3). Webhook and Google Sheets are generic JSON posts
 * (Sheets = an Apps Script web app the user deploys from docs/integrations/google-sheets.gs); HubSpot,
 * Pipedrive and Instantly use their public REST APIs with the user's own key.
 *
 * Returns ['sent' => n, 'failed' => n, 'message' => text]. Never throws for remote errors.
 */
final class LeadPusher
{
    public const KINDS = ['webhook', 'sheets', 'hubspot', 'pipedrive', 'instantly'];

    private const TIMEOUT = 20;

    /** @param list<array<string, mixed>> $leads */
    public function push(Integration $i, array $leads, ?int $searchId = null): array
    {
        if (! $leads) {
            return ['sent' => 0, 'failed' => 0, 'message' => 'No leads to send'];
        }
        try {
            return match ($i->kind) {
                'webhook' => $this->webhook($i->config, $leads, $searchId),
                'sheets' => $this->sheets($i->config, $leads, $searchId),
                'hubspot' => $this->hubspot($i->config, $leads),
                'pipedrive' => $this->pipedrive($i->config, $leads),
                'instantly' => $this->instantly($i->config, $leads),
                default => throw new InvalidArgumentException("unknown integration kind {$i->kind}"),
            };
        } catch (ConnectionException $e) {
            return ['sent' => 0, 'failed' => count($leads), 'message' => 'Could not connect: '.mb_substr($e->getMessage(), 0, 120)];
        }
    }

    /**
     * Google Sheets via the Apps Script web app (docs/integrations/google-sheets.gs). The script answers
     * HTTP 200 even when it refuses (wrong key), so its JSON is read, not just the status.
     */
    private function sheets(array $c, array $leads, ?int $searchId): array
    {
        self::assertPublicUrl($c['url']);
        $sent = 0;
        $added = 0;
        foreach (array_chunk($leads, 100) as $chunk) {
            $body = json_encode(['event' => 'leads.export', 'search_id' => $searchId, 'leads' => $chunk], JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
            $res = Http::withHeaders(['User-Agent' => 'LeadForge/0.1'])->timeout(self::TIMEOUT)->withBody($body, 'application/json')->post($c['url']);
            $failed = count($leads) - $sent;
            if (in_array($res->status(), [401, 403], true) || str_contains($res->body(), 'Access denied')) {
                return ['sent' => $sent, 'failed' => $failed, 'message' => 'Google refused access. In Apps Script: Deploy → Manage deployments → edit → "Who has access: Anyone", then Deploy.'];
            }
            if (! $res->successful()) {
                return ['sent' => $sent, 'failed' => $failed, 'message' => "Google answered HTTP {$res->status()}"];
            }
            $json = $res->json();
            if (! is_array($json) || ($json['ok'] ?? false) !== true) {
                $why = is_array($json) ? (string) ($json['error'] ?? 'unknown error') : 'not the LeadForge script';
                $hint = $why === 'bad key' ? ' Check that ?key= in the URL matches SHARED_KEY in the script.' : '';

                return ['sent' => $sent, 'failed' => $failed, 'message' => "The sheet refused the leads ({$why}).{$hint}"];
            }
            $sent += count($chunk);
            $added += (int) ($json['added'] ?? 0);
        }
        $skipped = $sent - $added;

        return ['sent' => $sent, 'failed' => 0, 'message' => "Sent {$sent} leads, {$added} new rows".($skipped > 0 ? " ({$skipped} already in the sheet)" : '')];
    }

    /** JSON in chunks of 100, signed with HMAC-SHA256 when a secret is set (header X-LeadForge-Signature). */
    private function webhook(array $c, array $leads, ?int $searchId): array
    {
        self::assertPublicUrl($c['url']);
        $sent = 0;
        foreach (array_chunk($leads, 100) as $chunk) {
            $body = json_encode(['event' => 'leads.export', 'search_id' => $searchId, 'sent_at' => now()->toIso8601String(), 'leads' => $chunk],
                JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
            $headers = ['Content-Type' => 'application/json', 'User-Agent' => 'LeadForge/0.1'];
            if (! empty($c['secret'])) {
                $headers['X-LeadForge-Signature'] = 'sha256='.hash_hmac('sha256', $body, $c['secret']);
            }
            $res = Http::withHeaders($headers)->timeout(self::TIMEOUT)->withBody($body, 'application/json')->post($c['url']);
            if (! $res->successful()) {
                return ['sent' => $sent, 'failed' => count($leads) - $sent, 'message' => "Endpoint answered HTTP {$res->status()}"];
            }
            $sent += count($chunk);
        }

        return ['sent' => $sent, 'failed' => 0, 'message' => "Sent {$sent} leads"];
    }

    /** Companies via the batch create API (private app token with crm.objects.companies.write). */
    private function hubspot(array $c, array $leads): array
    {
        $sent = 0;
        foreach (array_chunk($leads, 100) as $chunk) {
            $inputs = array_map(fn ($l) => ['properties' => array_filter([
                'name' => $l['name'], 'domain' => $l['domain'], 'phone' => $l['phone'], 'website' => $l['website'], 'address' => $l['address'],
            ], fn ($v) => $v !== null && $v !== '')], $chunk);
            $res = Http::withToken($c['token'])->timeout(self::TIMEOUT)->post('https://api.hubapi.com/crm/v3/objects/companies/batch/create', ['inputs' => $inputs]);
            if (! $res->successful()) {
                return ['sent' => $sent, 'failed' => count($leads) - $sent, 'message' => 'HubSpot: '.($res->json('message') ?? "HTTP {$res->status()}")];
            }
            $sent += count($chunk);
        }

        return ['sent' => $sent, 'failed' => 0, 'message' => "Created {$sent} companies in HubSpot"];
    }

    /** An organization per lead, plus a contact person carrying its email/phone when it has one. */
    private function pipedrive(array $c, array $leads): array
    {
        $base = 'https://api.pipedrive.com/v1';
        $sent = $failed = 0;
        foreach (array_slice($leads, 0, 200) as $l) {
            $org = Http::timeout(self::TIMEOUT)->post("{$base}/organizations?api_token=".urlencode($c['token']), array_filter([
                'name' => $l['name'], 'address' => $l['address'],
            ]));
            if (! $org->successful()) {
                $failed++;
                continue;
            }
            if ($l['email'] || $l['phone']) {
                Http::timeout(self::TIMEOUT)->post("{$base}/persons?api_token=".urlencode($c['token']), array_filter([
                    'name' => $l['name'], 'org_id' => $org->json('data.id'),
                    'email' => $l['email'] ? [['value' => $l['email'], 'primary' => true]] : null,
                    'phone' => $l['phone'] ? [['value' => $l['phone'], 'primary' => true]] : null,
                ]));
            }
            $sent++;
        }

        return ['sent' => $sent, 'failed' => $failed + max(0, count($leads) - 200),
            'message' => "Created {$sent} organizations in Pipedrive".(count($leads) > 200 ? ' (first 200 per send)' : '')];
    }

    /** Leads with a deliverable email go into an Instantly campaign (API v2). */
    private function instantly(array $c, array $leads): array
    {
        $sent = $skipped = 0;
        foreach ($leads as $l) {
            if (! $l['email'] || ! in_array($l['email_verdict'], ['valid', 'valid_soft', 'likely_valid'], true)) {
                $skipped++;

                continue;
            }
            $res = Http::withToken($c['api_key'])->timeout(self::TIMEOUT)->post('https://api.instantly.ai/api/v2/leads', array_filter([
                'campaign' => $c['campaign_id'], 'email' => $l['email'], 'company_name' => $l['name'], 'website' => $l['website'],
                'phone' => $l['phone'], 'personalization' => $l['icebreaker'] ?? null,
            ]));
            if (! $res->successful()) {
                return ['sent' => $sent, 'failed' => count($leads) - $sent - $skipped, 'message' => 'Instantly: '.($res->json('message') ?? "HTTP {$res->status()}")];
            }
            $sent++;
        }

        return ['sent' => $sent, 'failed' => 0, 'message' => "Added {$sent} leads to the campaign".($skipped ? ", skipped {$skipped} without a deliverable email" : '')];
    }

    /** SSRF guard: https only (http for localhost tunnels is refused too), host must resolve to public IPs. */
    public static function assertPublicUrl(string $url): void
    {
        $parts = parse_url($url);
        if (($parts['scheme'] ?? '') !== 'https' || empty($parts['host'])) {
            throw new InvalidArgumentException('Use an https:// URL.');
        }
        $ips = gethostbynamel($parts['host']) ?: [];
        if (! $ips) {
            throw new InvalidArgumentException('That host does not resolve.');
        }
        foreach ($ips as $ip) {
            if (! filter_var($ip, FILTER_VALIDATE_IP, FILTER_FLAG_NO_PRIV_RANGE | FILTER_FLAG_NO_RES_RANGE)) {
                throw new InvalidArgumentException('That host points to a private network.');
            }
        }
    }
}
