<?php

namespace App\Mcp\Tools;

use App\Mcp\Concerns\ChecksAccess;
use App\Mcp\LeadPresenter;
use App\Models\Business;
use Illuminate\Contracts\JsonSchema\JsonSchema;
use Laravel\Mcp\Request;
use Laravel\Mcp\Response;
use Laravel\Mcp\ResponseFactory;
use Laravel\Mcp\Server\Attributes\Description;
use Laravel\Mcp\Server\Attributes\Name;
use Laravel\Mcp\Server\Tool;
use Laravel\Mcp\Server\Tools\Annotations\IsReadOnly;

#[IsReadOnly]
#[Name('get_lead')]
#[Description('Everything LeadForge knows about one lead: score with the reason for each part, contacts with their source and verification, buying signals with evidence links, company registry entry (UK), website platform, sources and the suggested opener.')]
class GetLead extends Tool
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
        $id = $request->validate(['id' => ['required', 'integer']])['id'];
        $lead = Business::query()->inWorkspace($request->user()->currentWorkspaceId())
            ->with(['contacts', 'signals', 'registration', 'sourceRecords:id,source'])->find($id);
        if ($lead === null) {
            return Response::error("No lead {$id} in this workspace.");
        }

        return Response::structured(LeadPresenter::detail($lead));
    }

    public function schema(JsonSchema $schema): array
    {
        return ['id' => $schema->integer()->required()->description('Lead id from find_leads or pipeline_summary.')];
    }
}
