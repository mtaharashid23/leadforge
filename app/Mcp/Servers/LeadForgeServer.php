<?php

namespace App\Mcp\Servers;

use App\Mcp\Tools\FindLeads;
use App\Mcp\Tools\GetLead;
use App\Mcp\Tools\ListSearches;
use App\Mcp\Tools\PipelineSummary;
use App\Mcp\Tools\StartSearch;
use Laravel\Mcp\Server;
use Laravel\Mcp\Server\Attributes\Instructions;
use Laravel\Mcp\Server\Attributes\Name;
use Laravel\Mcp\Server\Attributes\Version;

#[Name('LeadForge')]
#[Version('1.0.0')]
#[Instructions(<<<'TXT'
LeadForge finds local businesses (leads) from public data and scores them 0-100 for how well they fit the user's niche.
Start with list_searches to see which searches exist, then find_leads (optionally with a search_id and filters) to get leads, and get_lead for the full record of one lead.
pipeline_summary shows how many leads are shortlisted, contacted, replied, won and lost.
Every field comes from a public source; quote evidence links when you cite a buying signal. Share each lead's url so the user can open it in LeadForge.
start_search (only with a token allowed to start searches) runs in the background for several minutes; tell the user it started and check back with list_searches.
TXT)]
class LeadForgeServer extends Server
{
    protected array $tools = [
        ListSearches::class,
        FindLeads::class,
        GetLead::class,
        PipelineSummary::class,
        StartSearch::class,
    ];
}
