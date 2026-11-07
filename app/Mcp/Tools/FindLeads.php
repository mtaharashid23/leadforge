<?php

namespace App\Mcp\Tools;

use App\Mcp\Concerns\ChecksAccess;
use App\Mcp\LeadPresenter;
use App\Models\Business;
use App\Models\BusinessSignal;
use App\Models\Search;
use App\Queries\LeadQuery;
use Illuminate\Contracts\JsonSchema\JsonSchema;
use Illuminate\Validation\Rule;
use Laravel\Mcp\Request;
use Laravel\Mcp\Response;
use Laravel\Mcp\ResponseFactory;
use Laravel\Mcp\Server\Attributes\Description;
use Laravel\Mcp\Server\Attributes\Name;
use Laravel\Mcp\Server\Tool;
use Laravel\Mcp\Server\Tools\Annotations\IsReadOnly;

#[IsReadOnly]
#[Name('find_leads')]
#[Description('Find leads (businesses) in this workspace, best score first. Optionally limit to one search, and filter by text in the name, category or address (e.g. q="uniform"), tier, pipeline status, contactability (email, deliverable email, phone, website), a buying signal (hiring, new_listing, new_domain, site_changed, new_company, reviews, closed or any), website platform or minimum rating. Every lead has a url that opens it in LeadForge.')]
class FindLeads extends Tool
{
    use ChecksAccess;

    private const MAX = 50;

    protected function permission(): string
    {
        return 'leads.view';
    }

    public function handle(Request $request): Response|ResponseFactory
    {
        if (! $this->allowed($request)) {
            return Response::error('Your role cannot view leads.');
        }
        $f = $request->validate([
            ...LeadQuery::rules(),
            'search_id' => ['sometimes', 'integer'],
            'status' => ['sometimes', 'array'],
            'status.*' => ['string', Rule::in(Business::STATUSES)],
            'limit' => ['sometimes', 'integer', 'min:1', 'max:'.self::MAX],
        ]);
        $ws = $request->user()->currentWorkspaceId();
        if (isset($f['search_id'])) {
            $search = Search::inWorkspace($ws)->where('type', 'leads')->find($f['search_id']);
            if ($search === null) {
                return Response::error("No search {$f['search_id']} in this workspace. Use list_searches to see the ids.");
            }
            $q = LeadQuery::for($search, $f);
            if (! empty($f['status'])) {
                $q->whereIn('businesses.status', $f['status']);
            }
        } else {
            $q = LeadQuery::forWorkspace($ws, $f);
        }
        $total = (clone $q)->count();
        $leads = $q->with('signals:id,business_id,kind')->limit($f['limit'] ?? 20)->get();

        return Response::structured([
            'total_matching' => $total,
            'returned' => $leads->count(),
            'leads' => $leads->map(fn (Business $b) => LeadPresenter::row($b, $f['search_id'] ?? null))->values()->all(),
        ]);
    }

    public function schema(JsonSchema $schema): array
    {
        return [
            'search_id' => $schema->integer()->description('Only leads found by this search (see list_searches). Omit for the whole workspace.'),
            'q' => $schema->string()->max(100)->description('Text in the business name, category or address, e.g. "uniform".'),
            'tier' => $schema->array()->items($schema->string()->enum(LeadQuery::TIERS))->description('Score tiers to include.'),
            'status' => $schema->array()->items($schema->string()->enum(Business::STATUSES))->description('Pipeline statuses to include.'),
            'has_email' => $schema->boolean()->description('Has a published email that did not fail verification.'),
            'deliverable_email' => $schema->boolean()->description('Email verified as deliverable.'),
            'has_phone' => $schema->boolean(),
            'has_website' => $schema->boolean(),
            'has_whatsapp' => $schema->boolean(),
            'signal' => $schema->string()->enum(['any', ...BusinessSignal::KINDS])->description('Has this buying signal.'),
            'platform' => $schema->string()->enum(array_keys(LeadQuery::PLATFORMS))->description('Website runs on this platform.'),
            'min_rating' => $schema->number()->min(0)->max(5),
            'sort' => $schema->string()->enum(LeadQuery::SORTS)->description('Default -score (best first).'),
            'limit' => $schema->integer()->min(1)->max(self::MAX)->description('How many leads (default 20).'),
        ];
    }
}
