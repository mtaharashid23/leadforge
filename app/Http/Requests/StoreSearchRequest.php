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
        return [
            'type' => ['required', 'string', 'in:demo'],
            'params' => ['required', 'array'],
            'params.steps' => ['required', 'integer', 'min:1', 'max:100'],
            'params.step_seconds' => ['sometimes', 'numeric', 'min:0', 'max:5'],
        ];
    }
}
