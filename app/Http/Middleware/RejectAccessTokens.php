<?php

namespace App\Http\Middleware;

use Closure;
use Illuminate\Http\Request;
use Laravel\Sanctum\PersonalAccessToken;
use Symfony\Component\HttpFoundation\Response;

/**
 * The REST API is for the signed-in web app only. Access tokens (today: MCP tokens) work on /mcp alone,
 * so a token given to an AI client can never edit, delete or export through the REST API.
 */
class RejectAccessTokens
{
    public function handle(Request $request, Closure $next): Response
    {
        if ($request->user()?->currentAccessToken() instanceof PersonalAccessToken) {
            return response()->json(['message' => 'Access tokens only work on the MCP endpoint.', 'code' => 'token_not_allowed'], 403);
        }

        return $next($request);
    }
}
