<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;

/**
 * A dated, evidence-linked buying signal (spec §10 Timing). Written by workers only; the API reads it.
 */
class BusinessSignal extends Model
{
    public const KINDS = ['hiring', 'new_listing', 'new_domain', 'site_changed', 'new_company', 'ads', 'reviews', 'closed'];

    public $timestamps = false;

    protected $guarded = ['*'];

    protected function casts(): array
    {
        return ['observed_at' => 'datetime', 'detected_at' => 'datetime', 'data' => 'array'];
    }
}
