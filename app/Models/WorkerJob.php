<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;

/** Row in the Postgres work queue consumed by the Python workers (spec §12). */
class WorkerJob extends Model
{
    protected $guarded = ['*'];

    protected function casts(): array
    {
        return [
            'payload' => 'array',
            'run_after' => 'datetime',
            'locked_until' => 'datetime',
        ];
    }

    public function search(): BelongsTo
    {
        return $this->belongsTo(Search::class);
    }
}
