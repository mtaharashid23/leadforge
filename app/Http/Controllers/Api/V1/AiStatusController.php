<?php

namespace App\Http\Controllers\Api\V1;

use App\Http\Controllers\Controller;
use App\Support\Llm;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;

/**
 * Free-AI status for the dashboard (spec §27): which mode is on, which providers have a key or URL,
 * and the last 7 days of calls for this workspace. Keys are never returned.
 */
class AiStatusController extends Controller
{
    public function __invoke(Request $request): JsonResponse
    {
        $mode = Llm::mode();
        $providers = Llm::providers();
        $active = Llm::ready();
        $usage = DB::table('llm_usage')
            ->where('workspace_id', $request->user()->currentWorkspaceId())
            ->where('created_at', '>=', now()->subDays(7))
            ->selectRaw('task, count(*) AS calls, sum(CASE WHEN ok THEN 1 ELSE 0 END) AS ok, sum(CASE WHEN cached THEN 1 ELSE 0 END) AS cached')
            ->groupBy('task')->get();

        return response()->json(['data' => ['mode' => $mode, 'active' => $active, 'providers' => $providers, 'usage_7d' => $usage]]);
    }
}
