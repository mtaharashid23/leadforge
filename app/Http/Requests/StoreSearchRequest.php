<?php

namespace App\Http\Requests;

use Illuminate\Foundation\Http\FormRequest;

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
            'leads' => [
                'params.keywords' => ['required', 'array', 'min:1', 'max:5'],
                'params.keywords.*' => ['required', 'string', 'min:2', 'max:60'],
                'params.preset' => ['sometimes', 'nullable', 'string', 'max:40'],
                'params.lat' => ['required', 'numeric', 'between:-90,90'],
                'params.lng' => ['required', 'numeric', 'between:-180,180'],
                'params.radius_km' => ['required', 'numeric', 'min:0.5', 'max:25'],
                'params.country' => ['required', 'string', 'size:2', 'alpha'],
                'params.place_label' => ['sometimes', 'nullable', 'string', 'max:200'],
                'params.sources' => ['required', 'array', 'min:1'],
                'params.sources.*' => ['required', 'string', 'in:maps,osm,fsq'],
            ],
            default => [
                'params.steps' => ['required', 'integer', 'min:1', 'max:100'],
                'params.step_seconds' => ['sometimes', 'numeric', 'min:0', 'max:5'],
            ],
        };
    }
}
