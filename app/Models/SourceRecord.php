<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;

/** Raw record from one public source; shared cache across workspaces (spec §23.5). */
class SourceRecord extends Model
{
    public $timestamps = false;

    protected $guarded = ['*'];

    protected function casts(): array
    {
        return ['payload' => 'array', 'fetched_at' => 'datetime'];
    }
}
