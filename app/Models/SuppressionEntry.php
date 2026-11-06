<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;

/** Do-not-contact entry. Only a SHA-256 of the normalised value is kept, so it survives lead deletion. */
class SuppressionEntry extends Model
{
    public $timestamps = false;

    protected $guarded = ['*'];
}
