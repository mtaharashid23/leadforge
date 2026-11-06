<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;

/** One keep / maybe / reject label for a lead in a workspace (spec §10). Written by FeedbackController. */
class LeadFeedback extends Model
{
    protected $table = 'lead_feedback';

    protected $guarded = ['*'];

    protected function casts(): array
    {
        return ['reasons' => 'array'];
    }
}
