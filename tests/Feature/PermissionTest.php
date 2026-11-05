<?php

namespace Tests\Feature;

use App\Support\Permissions;
use Illuminate\Foundation\Testing\RefreshDatabase;
use Illuminate\Support\Facades\Gate;
use Tests\Concerns\CreatesWorkspaceUsers;
use Tests\TestCase;

class PermissionTest extends TestCase
{
    use CreatesWorkspaceUsers, RefreshDatabase;

    public function test_viewer_lacks_searches_run(): void
    {
        $viewer = $this->makeUser('viewer');

        $this->assertTrue(Gate::forUser($viewer)->denies('searches.run'));
        $this->assertTrue(Gate::forUser($viewer)->allows('searches.view'));
    }

    public function test_owner_has_all_permissions(): void
    {
        $owner = $this->makeUser('owner');

        foreach (Permissions::ALL as $perm) {
            $this->assertTrue(Gate::forUser($owner)->allows($perm), $perm);
        }
    }

    public function test_admin_cannot_manage_settings(): void
    {
        $admin = $this->makeUser('admin');

        $this->assertTrue(Gate::forUser($admin)->denies('settings.manage'));
        $this->assertTrue(Gate::forUser($admin)->allows('compliance.manage'));
    }

    public function test_role_is_scoped_to_current_workspace(): void
    {
        $user = $this->makeUser('owner');
        $other = \App\Models\Workspace::create(['name' => 'Other']);
        \App\Models\Membership::create(['user_id' => $user->id, 'workspace_id' => $other->id, 'role' => 'viewer']);

        $user->forceFill(['current_workspace_id' => $other->id])->save();

        $this->assertTrue(Gate::forUser($user->fresh())->denies('searches.run'));
    }
}
