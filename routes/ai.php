<?php

use App\Http\Middleware\BindMcpToken;
use App\Mcp\Servers\LeadForgeServer;
use Laravel\Mcp\Facades\Mcp;

/*
 * MCP server (Phase 4 Task 8, Streamable HTTP). Bearer token from Integrations → AI assistants; the token
 * fixes the workspace, each tool checks the user's role and the token's abilities (mcp:read / mcp:write).
 */
Mcp::web('/mcp', LeadForgeServer::class)
    ->middleware(['auth:sanctum', BindMcpToken::class, 'can:exports.run', 'throttle:60,1']);
