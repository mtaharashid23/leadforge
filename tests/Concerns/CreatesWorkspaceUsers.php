<?php

namespace Tests\Concerns;

use App\Models\Membership;
use App\Models\User;
use App\Models\Workspace;

trait CreatesWorkspaceUsers
{
    protected function makeUser(string $role = 'owner', ?Workspace $workspace = null, string $password = 'secret-pass'): User
    {
        $workspace ??= Workspace::create(['name' => 'WS '.uniqid()]);

        $user = User::factory()->create(['password' => $password]);
        Membership::create(['user_id' => $user->id, 'workspace_id' => $workspace->id, 'role' => $role]);
        $user->forceFill(['current_workspace_id' => $workspace->id])->save();

        return $user->fresh();
    }

    /** Sanctum only starts a session for requests that look like they come from the SPA. */
    protected function spa(): static
    {
        return $this->withHeaders(['Referer' => 'http://lead-finder-tool.test', 'Accept' => 'application/json']);
    }
}
