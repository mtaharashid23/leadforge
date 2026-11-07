<?php

namespace App\Mcp\Concerns;

use Laravel\Mcp\Request;

/**
 * A tool is listed and runs only when the user's role in the token's workspace has the permission, and,
 * for tools that change something, the token was created with "start searches" (mcp:write).
 */
trait ChecksAccess
{
    abstract protected function permission(): string;

    protected function writes(): bool
    {
        return false;
    }

    public function shouldRegister(Request $request): bool
    {
        return $this->allowed($request);
    }

    protected function allowed(Request $request): bool
    {
        $user = $request->user();
        if ($user === null || ! $user->hasPermission($this->permission())) {
            return false;
        }

        return ! $this->writes() || (bool) $user->currentAccessToken()?->can('mcp:write');
    }
}
