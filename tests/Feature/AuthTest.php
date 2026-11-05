<?php

namespace Tests\Feature;

use App\Support\Permissions;
use Illuminate\Foundation\Testing\RefreshDatabase;
use Tests\Concerns\CreatesWorkspaceUsers;
use Tests\TestCase;

class AuthTest extends TestCase
{
    use CreatesWorkspaceUsers, RefreshDatabase;

    public function test_login_returns_user_with_role_and_permissions(): void
    {
        $user = $this->makeUser('member');

        $res = $this->spa()->postJson('/api/v1/auth/login', ['email' => $user->email, 'password' => 'secret-pass']);

        $res->assertOk()
            ->assertJsonPath('data.id', $user->id)
            ->assertJsonPath('data.workspace_id', $user->current_workspace_id)
            ->assertJsonPath('data.role', 'member');
        $this->assertEqualsCanonicalizing(Permissions::MAP['member'], $res->json('data.permissions'));
        $this->assertAuthenticatedAs($user, 'web');
    }

    public function test_login_with_bad_password_is_422(): void
    {
        $user = $this->makeUser();

        $this->spa()->postJson('/api/v1/auth/login', ['email' => $user->email, 'password' => 'wrong'])
            ->assertStatus(422)
            ->assertJsonValidationErrors('email');
        $this->assertGuest('web');
    }

    public function test_me_requires_auth_401(): void
    {
        $this->spa()->getJson('/api/v1/auth/me')->assertUnauthorized();
    }

    public function test_me_returns_current_user(): void
    {
        $user = $this->makeUser('viewer');

        $this->actingAs($user)->spa()->getJson('/api/v1/auth/me')
            ->assertOk()
            ->assertJsonPath('data.role', 'viewer');
    }

    public function test_logout_ends_session(): void
    {
        $user = $this->makeUser();

        $this->actingAs($user, 'web')->spa()->postJson('/api/v1/auth/logout')->assertNoContent();
        $this->assertGuest('web');
    }
}
