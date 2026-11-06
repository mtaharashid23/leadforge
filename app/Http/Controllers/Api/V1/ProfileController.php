<?php

namespace App\Http\Controllers\Api\V1;

use App\Http\Controllers\Controller;
use App\Models\NicheProfile;
use App\Models\WorkerJob;
use App\Support\NichePresets;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;
use Illuminate\Http\Response;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Str;
use Illuminate\Validation\Rule;

/** Niche profiles (spec §6). Built-in presets are copied into the workspace the first time it lists them. */
class ProfileController extends Controller
{
    public function index(Request $request): JsonResponse
    {
        $workspaceId = $request->user()->currentWorkspaceId();
        $this->ensurePresets($workspaceId);

        return response()->json(['data' => NicheProfile::inWorkspace($workspaceId)->orderByDesc('is_preset')->orderBy('name')->get()
            ->map(fn (NicheProfile $p) => $this->present($p))->values()]);
    }

    public function show(Request $request, int $profile): JsonResponse
    {
        return response()->json(['data' => $this->present($this->find($request, $profile))]);
    }

    public function store(Request $request): JsonResponse
    {
        $workspaceId = $request->user()->currentWorkspaceId();
        $data = $request->validate($this->rules());
        $profile = new NicheProfile;
        $profile->forceFill([
            ...$this->clean($data),
            'workspace_id' => $workspaceId,
            'slug' => $this->uniqueSlug($workspaceId, $data['name']),
            'is_preset' => false,
        ])->save();

        return response()->json(['data' => $this->present($profile->refresh())], 201);
    }

    public function update(Request $request, int $profile): JsonResponse
    {
        $p = $this->find($request, $profile);
        $data = $request->validate($this->rules());
        $p->forceFill([...$this->clean($data), 'version' => $p->version + 1])->save();

        return response()->json(['data' => $this->present($p->refresh())]);
    }

    /** Queue keyword suggestions (rules always; AI too when a provider is configured). The UI polls show(). */
    public function suggest(Request $request, int $profile): JsonResponse
    {
        $p = $this->find($request, $profile);
        $data = $request->validate(['country' => ['sometimes', 'nullable', 'string', 'size:2', 'alpha']]);
        $p->forceFill(['suggestions' => null])->save();
        (new WorkerJob)->forceFill([
            'workspace_id' => $p->workspace_id,
            'type' => 'profile.suggest',
            'payload' => ['profile_id' => $p->id, 'country' => isset($data['country']) ? strtoupper($data['country']) : null],
        ])->save();

        return response()->json(['data' => ['status' => 'queued']], 202);
    }

    public function destroy(Request $request, int $profile): Response
    {
        $this->find($request, $profile)->delete(); // searches keep their own copy (params.profile)

        return response()->noContent();
    }

    /** @return array<string, mixed> */
    private function rules(): array
    {
        $list = fn (int $max, int $len) => [['sometimes', 'array', "max:{$max}"], ['string', 'min:2', "max:{$len}"]];
        [$kw, $kwItem] = $list(5, 60);
        [$syn, $synItem] = $list(20, 60);
        [$exc, $excItem] = $list(20, 60);

        return [
            'name' => ['required', 'string', 'min:2', 'max:120'],
            'offer' => ['nullable', 'string', 'max:200'],
            'ideal_customer' => ['nullable', 'string', 'max:2000'],
            'keywords' => ['required', 'array', 'min:1', 'max:5'], 'keywords.*' => $kwItem,
            'synonyms' => $syn, 'synonyms.*' => $synItem,
            'exclusions' => $exc, 'exclusions.*' => $excItem,
            'need_signals' => ['sometimes', 'array'], 'need_signals.*' => ['string', Rule::in(NichePresets::NEED_SIGNALS)],
        ];
    }

    /** @return array<string, mixed> */
    private function clean(array $d): array
    {
        $norm = fn (array $xs) => array_values(array_unique(array_filter(array_map(
            fn ($x) => mb_strtolower(preg_replace('/\s+/', ' ', trim((string) $x))), $xs))));

        return [
            'name' => trim($d['name']),
            'offer' => isset($d['offer']) ? trim($d['offer']) : null,
            'ideal_customer' => isset($d['ideal_customer']) ? trim($d['ideal_customer']) : null,
            'keywords' => $norm($d['keywords']),
            'synonyms' => $norm($d['synonyms'] ?? []),
            'exclusions' => $norm($d['exclusions'] ?? []),
            'need_signals' => array_values(array_unique($d['need_signals'] ?? [])),
        ];
    }

    private function ensurePresets(int $workspaceId): void
    {
        if (NicheProfile::inWorkspace($workspaceId)->where('is_preset', true)->exists()) {
            return;
        }
        DB::transaction(function () use ($workspaceId) {
            foreach (NichePresets::all() as $preset) {
                $p = new NicheProfile;
                $p->forceFill([...$preset, 'workspace_id' => $workspaceId, 'is_preset' => true])->save();
            }
        });
    }

    private function uniqueSlug(int $workspaceId, string $name): string
    {
        $base = Str::slug($name) ?: 'profile';
        $slug = $base;
        for ($i = 2; NicheProfile::inWorkspace($workspaceId)->where('slug', $slug)->exists(); $i++) {
            $slug = "{$base}-{$i}";
        }

        return $slug;
    }

    private function find(Request $request, int $id): NicheProfile
    {
        return NicheProfile::inWorkspace($request->user()->currentWorkspaceId())->findOrFail($id);
    }

    /** @return array<string, mixed> */
    private function present(NicheProfile $p): array
    {
        return [
            'id' => $p->id, 'slug' => $p->slug, 'name' => $p->name, 'offer' => $p->offer, 'ideal_customer' => $p->ideal_customer,
            'keywords' => $p->keywords, 'synonyms' => $p->synonyms, 'exclusions' => $p->exclusions, 'need_signals' => $p->need_signals,
            'is_preset' => $p->is_preset, 'version' => $p->version, 'updated_at' => $p->updated_at?->toIso8601String(),
            'suggestions' => $p->suggestions,
        ];
    }
}
