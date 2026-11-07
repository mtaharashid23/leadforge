<?php

namespace App\Http\Middleware;

use Closure;
use Illuminate\Http\Request;
use Laravel\Sanctum\PersonalAccessToken;
use Symfony\Component\HttpFoundation\Response;

/**
 * The MCP endpoint accepts only LeadForge MCP tokens (never a browser session), and runs the request in
 * the token's workspace. A user removed from that workspace loses access at once.
 */
class BindMcpToken
{
    public function handle(Request $request, Closure $next): Response
    {
        $user = $request->user();
        $token = $user?->currentAccessToken();
        if (! $token instanceof PersonalAccessToken || ! $token->can('mcp:read') || $token->workspace_id === null) {
            return response()->json(['message' => 'Use a LeadForge MCP token (Integrations → AI assistants).', 'code' => 'mcp_token_required'], 401);
        }
        if ($user->roleIn((int) $token->workspace_id) === null) {
            return response()->json(['message' => 'This token\'s workspace is no longer yours.', 'code' => 'workspace_gone'], 403);
        }
        $user->actInWorkspace((int) $token->workspace_id);

        return $next($request);
    }
}
