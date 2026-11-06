<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;

class BusinessContact extends Model
{
    public $timestamps = false;

    protected $guarded = ['*'];

    protected function casts(): array
    {
        return [
            'checked_at' => 'datetime',
            'verified_at' => 'datetime',
            'verify_detail' => 'array',
            'seen_in' => 'array',
            'confidence' => 'float',
        ];
    }
}
