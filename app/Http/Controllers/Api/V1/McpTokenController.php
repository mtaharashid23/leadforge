<?php

namespace App\Http\Controllers\Api\V1;

use App\Http\Controllers\Controller;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;
use Illuminate\Http\Response;
use Illuminate\Validation\ValidationException;
use Laravel\Sanctum\PersonalAccessToken;

/**
 * MCP access tokens (Phase 4 Task 8): each belongs to the signed-in user AND the workspace open when it was
 * created. The plain token is shown once, on creation. "Read" lets an AI client look at searches and leads;
 * "read and start searches" also lets it start searches (only for roles that may run searches).
 */
class McpTokenController extends Controller
{
    private const MAX_PER_WORKSPACE = 10;

    public function index(Request $request): JsonResponse
    {
        return response()->json([
            'data' => $this->mine($request)->latest('id')->get()->map(fn (PersonalAccessToken $t) => $this->present($t))->values(),
            'meta' => ['endpoint' => url('/mcp'), 'can_write' => $request->user()->hasPermission('searches.run')],
        ]);
    }

    public function store(Request $request): JsonResponse
    {
        $data = $request->validate([
            'name' => ['required', 'string', 'min:2', 'max:60'],
            'write' => ['sometimes', 'boolean'],
        ]);
        $user = $request->user();
        if (! empty($data['write']) && ! $user->hasPermission('searches.run')) {
            throw ValidationException::withMessages(['write' => 'Your role cannot start searches, so the token cannot either.']);
        }
        if ($this->mine($request)->count() >= self::MAX_PER_WORKSPACE) {
            throw ValidationException::withMessages(['name' => 'You already have '.self::MAX_PER_WORKSPACE.' tokens here. Revoke one you no longer use.']);
        }

        $new = $user->createToken($data['name'], ! empty($data['write']) ? ['mcp:read', 'mcp:write'] : ['mcp:read']);
        $new->accessToken->forceFill(['workspace_id' => $user->currentWorkspaceId()])->save();

        return response()->json(['data' => [...$this->present($new->accessToken), 'plain_text' => $new->plainTextToken]], 201);
    }

    public function destroy(Request $request, int $token): Response
    {
        $this->mine($request)->findOrFail($token)->delete();

        return response()->noContent();
    }

    private function mine(Request $request)
    {
        $user = $request->user();

        return $user->tokens()->where('workspace_id', $user->currentWorkspaceId())
            ->whereJsonContains('abilities', 'mcp:read');
    }

    private function present(PersonalAccessToken $t): array
    {
        return [
            'id' => $t->id,
            'name' => $t->name,
            'access' => in_array('mcp:write', $t->abilities ?? [], true) ? 'read_write' : 'read',
            'last_used_at' => $t->last_used_at?->toIso8601String(),
            'created_at' => $t->created_at?->toIso8601String(),
        ];
    }
}
