<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

/** @mixin \App\Models\Search */
class SearchResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => $this->id,
            'type' => $this->type,
            'params' => $this->params,
            'status' => $this->status,
            'progress' => $this->progress,
            'saved_search_id' => $this->saved_search_id,
            'new_count' => $this->progress['new_count'] ?? null,
            'viewed_at' => $this->viewed_at?->toIso8601String(),
            'error' => $this->error,
            'started_at' => $this->started_at?->toIso8601String(),
            'finished_at' => $this->finished_at?->toIso8601String(),
            'created_at' => $this->created_at?->toIso8601String(),
            'updated_at' => $this->updated_at?->toIso8601String(),
        ];
    }
}
