<?php

namespace App\Mcp\Tools;

use App\Http\Controllers\Api\V1\PipelineController;
use App\Mcp\Concerns\ChecksAccess;
use App\Mcp\LeadPresenter;
use App\Models\Business;
use App\Queries\PipelineQuery;
use Illuminate\Contracts\JsonSchema\JsonSchema;
use Laravel\Mcp\Request;
use Laravel\Mcp\Response;
use Laravel\Mcp\ResponseFactory;
use Laravel\Mcp\Server\Attributes\Description;
use Laravel\Mcp\Server\Attributes\Name;
use Laravel\Mcp\Server\Tool;
use Laravel\Mcp\Server\Tools\Annotations\IsReadOnly;

#[IsReadOnly]
#[Name('pipeline_summary')]
#[Description('The sales pipeline across all searches: how many leads are shortlisted (kept, not yet contacted), contacted, replied, won and lost, with the top leads of each column.')]
class PipelineSummary extends Tool
{
    use ChecksAccess;

    protected function permission(): string
    {
        return 'leads.view';
    }

    public function handle(Request $request): Response|ResponseFactory
    {
        if (! $this->allowed($request)) {
            return Response::error('Your role cannot view leads.');
        }
        $top = $request->validate(['top' => ['sometimes', 'integer', 'min:0', 'max:20']])['top'] ?? 5;
        $ws = $request->user()->currentWorkspaceId();
        $columns = [];
        foreach (PipelineController::COLUMNS as $col) {
            $q = PipelineQuery::column($ws, $col);
            $columns[$col] = [
                'count' => (clone $q)->count(),
                'top' => $top ? $q->orderByDesc('businesses.score')->orderBy('businesses.id')->limit($top)->get()
                    ->map(fn (Business $b) => LeadPresenter::row($b))->values()->all() : [],
            ];
        }

        return Response::structured(['columns' => $columns, 'url' => url('/pipeline')]);
    }

    public function schema(JsonSchema $schema): array
    {
        return ['top' => $schema->integer()->min(0)->max(20)->description('Leads to show per column (default 5).')];
    }
}
