<?php

namespace App\Http\Controllers\Api\V1;

use App\Http\Controllers\Controller;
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
        $mode = strtolower((string) env('LLM_MODE', 'off'));
        $mode = in_array($mode, ['off', 'api', 'local'], true) ? $mode : 'off';
        $providers = [
            ['name' => 'groq', 'label' => 'Groq (free tier)', 'configured' => filled(env('GROQ_API_KEY')), 'model' => env('GROQ_MODEL', 'llama-3.1-8b-instant')],
            ['name' => 'gemini', 'label' => 'Google Gemini (free tier)', 'configured' => filled(env('GEMINI_API_KEY')), 'model' => env('GEMINI_MODEL', 'gemini-2.0-flash-lite')],
            ['name' => 'local', 'label' => 'Local model (Ollama / llama.cpp)', 'configured' => filled(env('LOCAL_LLM_URL')), 'model' => env('LOCAL_LLM_MODEL', 'qwen3:4b')],
        ];
        $active = match ($mode) {
            'api' => collect($providers)->whereIn('name', ['groq', 'gemini'])->where('configured', true)->isNotEmpty(),
            'local' => $providers[2]['configured'],
            default => false,
        };
        $usage = DB::table('llm_usage')
            ->where('workspace_id', $request->user()->currentWorkspaceId())
            ->where('created_at', '>=', now()->subDays(7))
            ->selectRaw('task, count(*) AS calls, sum(CASE WHEN ok THEN 1 ELSE 0 END) AS ok, sum(CASE WHEN cached THEN 1 ELSE 0 END) AS cached')
            ->groupBy('task')->get();

        return response()->json(['data' => ['mode' => $mode, 'active' => $active, 'providers' => $providers, 'usage_7d' => $usage]]);
    }
}
