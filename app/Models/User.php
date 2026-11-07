<?php

namespace App\Models;

use App\Support\Permissions;
use Database\Factories\UserFactory;
use Illuminate\Database\Eloquent\Attributes\Fillable;
use Illuminate\Database\Eloquent\Attributes\Hidden;
use Illuminate\Database\Eloquent\Factories\HasFactory;
use Illuminate\Database\Eloquent\Relations\HasMany;
use Illuminate\Foundation\Auth\User as Authenticatable;
use Illuminate\Notifications\Notifiable;
use Laravel\Sanctum\HasApiTokens;

// current_workspace_id is deliberately NOT fillable: it is a tenant boundary, set only via forceFill.
#[Fillable(['name', 'email', 'password'])]
#[Hidden(['password', 'remember_token'])]
class User extends Authenticatable
{
    /** @use HasFactory<UserFactory> */
    use HasApiTokens, HasFactory, Notifiable;

    /** @var array<int, string|null> per-request cache of role lookups */
    private array $roleCache = [];

    protected function casts(): array
    {
        return [
            'email_verified_at' => 'datetime',
            'password' => 'hashed',
        ];
    }

    public function memberships(): HasMany
    {
        return $this->hasMany(Membership::class);
    }

    /** Set for one request only (an MCP token's workspace); never saved, so the browser's choice is untouched. */
    private ?int $actingWorkspaceId = null;

    public function currentWorkspaceId(): ?int
    {
        return $this->actingWorkspaceId ?? $this->current_workspace_id;
    }

    public function actInWorkspace(int $workspaceId): void
    {
        $this->actingWorkspaceId = $workspaceId;
    }

    public function roleIn(int $workspaceId): ?string
    {
        if (! array_key_exists($workspaceId, $this->roleCache)) {
            $this->roleCache[$workspaceId] = $this->memberships()
                ->where('workspace_id', $workspaceId)
                ->value('role');
        }

        return $this->roleCache[$workspaceId];
    }

    public function currentRole(): ?string
    {
        $ws = $this->currentWorkspaceId();

        return $ws === null ? null : $this->roleIn($ws);
    }

    /** @return list<string> */
    public function permissions(): array
    {
        return Permissions::forRole($this->currentRole());
    }

    public function hasPermission(string $permission): bool
    {
        return in_array($permission, $this->permissions(), true);
    }
}
