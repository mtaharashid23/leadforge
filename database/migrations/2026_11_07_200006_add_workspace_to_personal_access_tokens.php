<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/**
 * MCP access tokens (Phase 4 Task 8) belong to one workspace: an AI client using the token only ever sees
 * that workspace, whichever workspace the user has open in the browser.
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::table('personal_access_tokens', function (Blueprint $t) {
            $t->foreignId('workspace_id')->nullable()->after('tokenable_id')->constrained()->cascadeOnDelete();
        });
    }

    public function down(): void
    {
        Schema::table('personal_access_tokens', function (Blueprint $t) {
            $t->dropConstrainedForeignId('workspace_id');
        });
    }
};
