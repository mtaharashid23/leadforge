<?php

namespace App\Http\Requests;

use Illuminate\Foundation\Http\FormRequest;
use Illuminate\Validation\Rule;

class StoreSearchRequest extends FormRequest
{
    public function authorize(): bool
    {
        return $this->user()->can('searches.run');
    }

    public function rules(): array
    {
        $rules = [
            'type' => ['required', 'string', 'in:demo,leads'],
            'params' => ['required', 'array'],
        ];

        return $rules + match ($this->input('type')) {
            'leads' => self::leadsRules('params', $this->user()?->currentWorkspaceId()),
            default => [
                'params.steps' => ['required', 'integer', 'min:1', 'max:100'],
                'params.step_seconds' => ['sometimes', 'numeric', 'min:0', 'max:5'],
            ],
        };
    }

    /** Rules for leads-search params under `$prefix` (shared with saved searches). */
    public static function leadsRules(string $prefix, ?int $workspaceId): array
    {
        $rules = [
                'params.keywords' => ['required', 'array', 'min:1', 'max:5'],
                'params.keywords.*' => ['required', 'string', 'min:2', 'max:60'],
                'params.preset' => ['sometimes', 'nullable', 'string', 'max:40'],
                'params.profile_id' => ['sometimes', 'nullable', 'integer',
                    Rule::exists('niche_profiles', 'id')->where('workspace_id', $workspaceId)],
                'params.lat' => ['required', 'numeric', 'between:-90,90'],
                'params.lng' => ['required', 'numeric', 'between:-180,180'],
                'params.radius_km' => ['required', 'numeric', 'min:0.5', 'max:25'],
                'params.country' => ['required', 'string', 'size:2', 'alpha'],
                'params.place_label' => ['sometimes', 'nullable', 'string', 'max:200'],
                'params.sources' => ['required', 'array', 'min:1'],
                'params.sources.*' => ['required', 'string', 'in:'.implode(',', \App\Actions\CreateSearch::SOURCES)],
        ];
        $out = [];
        foreach ($rules as $key => $rule) {
            $out[$prefix.substr($key, strlen('params'))] = $rule;
        }

        return $out;
    }
}
