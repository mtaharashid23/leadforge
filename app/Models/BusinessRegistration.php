<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;

/**
 * A lead's entry in a public company registry (Companies House for UK leads). Written by workers only;
 * the API reads it. outcome is matched, no_match or ambiguous; only matched rows carry company fields.
 */
class BusinessRegistration extends Model
{
    protected $guarded = ['*'];

    protected function casts(): array
    {
        return ['incorporated_on' => 'date', 'sic_codes' => 'array', 'fetched_at' => 'datetime'];
    }
}
