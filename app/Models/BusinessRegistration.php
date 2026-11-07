<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;

/**
 * A lead's entry in a public company registry (Companies House for UK leads). Written by workers only;
 * the API reads it. outcome is matched, dissolved, no_match or ambiguous; matched and dissolved rows carry company fields.
 */
class BusinessRegistration extends Model
{
    protected $guarded = ['*'];

    protected function casts(): array
    {
        return ['incorporated_on' => 'date', 'ceased_on' => 'date', 'sic_codes' => 'array', 'fetched_at' => 'datetime'];
    }
}
