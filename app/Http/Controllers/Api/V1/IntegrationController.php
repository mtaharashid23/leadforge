<?php

namespace App\Http\Controllers\Api\V1;

use App\Exports\LeadPayload;
use App\Exports\LeadPusher;
use App\Http\Controllers\Controller;
use App\Models\Business;
use App\Models\Integration;
use App\Models\Search;
use App\Queries\LeadQuery;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;
use Illuminate\Http\Response;
use Illuminate\Validation\Rule;
use Illuminate\Validation\ValidationException;
use InvalidArgumentException;

/** Destinations for leads (spec §19 Phase 3). Secrets are write-only: the API only ever shows a hint. */
class IntegrationController extends Controller
{
    private const MAX_PUSH = 1000;

    public function index(Request $request): JsonResponse
    {
        return response()->json(['data' => Integration::inWorkspace($request->user()->currentWorkspaceId())->orderBy('name')->get()
            ->map(fn (Integration $i) => $this->present($i))->values()]);
    }

    public function store(Request $request): JsonResponse
    {
        $data = $request->validate([
            'kind' => ['required', Rule::in(LeadPusher::KINDS)],
            'name' => ['required', 'string', 'min:2', 'max:80'],
            'config' => ['required', 'array'],
        ]);
        $config = $this->config($data['kind'], $data['config']);
        $i = new Integration;
        $i->forceFill(['workspace_id' => $request->user()->currentWorkspaceId(), 'kind' => $data['kind'], 'name' => trim($data['name']),
            'config' => $config, 'active' => true])->save();

        return response()->json(['data' => $this->present($i)], 201);
    }

    public function update(Request $request, int $integration): JsonResponse
    {
        $i = $this->find($request, $integration);
        $data = $request->validate(['name' => ['sometimes', 'string', 'min:2', 'max:80'], 'active' => ['sometimes', 'boolean'], 'config' => ['sometimes', 'array']]);
        $sets = array_intersect_key($data, array_flip(['name', 'active']));
        if (isset($data['config'])) {
            // Blank secret fields keep the stored value, so the form never needs to show a secret.
            $merged = array_merge($i->config, array_filter($data['config'], fn ($v) => $v !== null && $v !== ''));
            $sets['config'] = $this->config($i->kind, $merged);
        }
        $i->forceFill($sets)->save();

        return response()->json(['data' => $this->present($i)]);
    }

    public function destroy(Request $request, int $integration): Response
    {
        $this->find($request, $integration)->delete();

        return response()->noContent();
    }

    /** Sends one clearly fake lead so the user can see it arrive. */
    public function test(Request $request, int $integration, LeadPusher $pusher): JsonResponse
    {
        $i = $this->find($request, $integration);
        $sample = ['id' => 0, 'name' => 'LeadForge test lead', 'category' => 'Test', 'address' => null, 'lat' => null, 'lng' => null,
            'website' => 'https://example.com', 'domain' => 'example.com', 'email' => 'test@example.com', 'email_verdict' => 'likely_valid',
            'phone' => null, 'phone_verdict' => null, 'whatsapp' => null, 'facebook' => null, 'instagram' => null, 'linkedin' => null,
            'rating' => null, 'score' => 0, 'tier' => null, 'status' => 'new', 'sources' => [], 'icebreaker' => null];
        $result = $pusher->push($i, [$sample]);
        $this->record($i, $result);

        return response()->json(['data' => $result], $result['failed'] ? 502 : 200);
    }

    /** Send the leads of one search (with the same filters as the table/export) to an integration. */
    public function push(Request $request, int $search, LeadPusher $pusher): JsonResponse
    {
        $ws = $request->user()->currentWorkspaceId();
        $search = Search::inWorkspace($ws)->findOrFail($search);
        $filters = $request->validate(['integration_id' => ['required', 'integer']] + LeadQuery::rules());
        $i = Integration::inWorkspace($ws)->where('active', true)->findOrFail($filters['integration_id']);
        $filters['include_suppressed'] = false;

        $leads = LeadQuery::for($search, $filters)->with(['contacts', 'sourceRecords:id,source'])->limit(self::MAX_PUSH)->get()
            ->map(fn (Business $b) => LeadPayload::from($b))->all();
        $result = $pusher->push($i, $leads, $search->id);
        $this->record($i, $result);

        return response()->json(['data' => $result + ['capped' => count($leads) >= self::MAX_PUSH]], $result['sent'] || ! $leads ? 200 : 502);
    }

    /** @return array<string, string> */
    private function config(string $kind, array $c): array
    {
        $need = ['webhook' => ['url'], 'sheets' => ['url'], 'hubspot' => ['token'], 'pipedrive' => ['token'], 'instantly' => ['api_key', 'campaign_id']][$kind];
        $out = [];
        foreach ([...$need, 'secret'] as $k) {
            if (isset($c[$k]) && is_string($c[$k]) && trim($c[$k]) !== '') {
                $out[$k] = trim($c[$k]);
            }
        }
        foreach ($need as $k) {
            if (! isset($out[$k])) {
                throw ValidationException::withMessages(["config.{$k}" => 'This field is required.']);
            }
        }
        if (isset($out['url'])) {
            try {
                LeadPusher::assertPublicUrl($out['url']);
            } catch (InvalidArgumentException $e) {
                throw ValidationException::withMessages(['config.url' => $e->getMessage()]);
            }
        }

        return $out;
    }

    private function record(Integration $i, array $result): void
    {
        $i->forceFill(['last_used_at' => now(), 'last_result' => mb_substr($result['message'], 0, 200)])->save();
    }

    private function find(Request $request, int $id): Integration
    {
        return Integration::inWorkspace($request->user()->currentWorkspaceId())->findOrFail($id);
    }

    /** @return array<string, mixed> */
    private function present(Integration $i): array
    {
        $c = $i->config;
        $hint = match ($i->kind) {
            'webhook', 'sheets' => parse_url($c['url'] ?? '', PHP_URL_HOST),
            'instantly' => 'campaign …'.substr($c['campaign_id'] ?? '', -4),
            default => 'key …'.substr($c['token'] ?? '', -4),
        };

        return ['id' => $i->id, 'kind' => $i->kind, 'name' => $i->name, 'active' => $i->active, 'target' => $hint,
            'signed' => ! empty($c['secret']), 'last_used_at' => $i->last_used_at?->toIso8601String(), 'last_result' => $i->last_result];
    }
}
