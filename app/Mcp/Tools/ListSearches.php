<?php

namespace App\Mcp\Tools;

use App\Mcp\Concerns\ChecksAccess;
use App\Mcp\LeadPresenter;
use App\Models\Search;
use Illuminate\Contracts\JsonSchema\JsonSchema;
use Laravel\Mcp\Request;
use Laravel\Mcp\Response;
use Laravel\Mcp\ResponseFactory;
use Laravel\Mcp\Server\Attributes\Description;
use Laravel\Mcp\Server\Attributes\Name;
use Laravel\Mcp\Server\Tool;
use Laravel\Mcp\Server\Tools\Annotations\IsReadOnly;

#[IsReadOnly]
#[Name('list_searches')]
#[Description('List the lead searches in this LeadForge workspace, newest first: niche keywords, place, status and how many businesses / emails each found. Use the id with find_leads.')]
class ListSearches extends Tool
{
    use ChecksAccess;

    protected function permission(): string
    {
        return 'searches.view';
    }

    public function handle(Request $request): Response|ResponseFactory
    {
        if (! $this->allowed($request)) {
            return Response::error('Your role cannot view searches.');
        }
        $data = $request->validate(['limit' => ['sometimes', 'integer', 'min:1', 'max:50'], 'status' => ['sometimes', 'string', 'in:queued,running,done,failed,cancelled']]);
        $searches = Search::inWorkspace($request->user()->currentWorkspaceId())->where('type', 'leads')
            ->when($data['status'] ?? null, fn ($q, $s) => $q->where('status', $s))
            ->latest('id')->limit($data['limit'] ?? 10)->get();

        return Response::structured(['searches' => $searches->map(fn (Search $s) => LeadPresenter::search($s))->values()->all()]);
    }

    public function schema(JsonSchema $schema): array
    {
        return [
            'limit' => $schema->integer()->min(1)->max(50)->description('How many searches (default 10).'),
            'status' => $schema->string()->enum(['queued', 'running', 'done', 'failed', 'cancelled'])->description('Only searches with this status.'),
        ];
    }
}
