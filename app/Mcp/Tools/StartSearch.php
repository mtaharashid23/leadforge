<?php

namespace App\Mcp\Tools;

use App\Actions\CreateSearch;
use App\Http\Requests\StoreSearchRequest;
use App\Mcp\Concerns\ChecksAccess;
use App\Mcp\LeadPresenter;
use App\Support\Geocoder;
use Illuminate\Contracts\JsonSchema\JsonSchema;
use Illuminate\Support\Facades\RateLimiter;
use Illuminate\Support\Facades\Validator;
use Laravel\Mcp\Request;
use Laravel\Mcp\Response;
use Laravel\Mcp\ResponseFactory;
use Laravel\Mcp\Server\Attributes\Description;
use Laravel\Mcp\Server\Attributes\Name;
use Laravel\Mcp\Server\Tool;

#[Name('start_search')]
#[Description('Start a new lead search: niche keywords (1-5, e.g. ["dentist"]) around a place (a city or neighbourhood, e.g. "Clifton, Karachi"). Runs in the background and takes minutes; check it with list_searches, then read results with find_leads. Needs a token allowed to start searches.')]
class StartSearch extends Tool
{
    use ChecksAccess;

    private const PER_HOUR = 10;

    protected function permission(): string
    {
        return 'searches.run';
    }

    protected function writes(): bool
    {
        return true;
    }

    public function handle(Request $request, Geocoder $geocoder, CreateSearch $create): Response|ResponseFactory
    {
        if (! $this->allowed($request)) {
            return Response::error('This token or your role cannot start searches.');
        }
        $in = $request->validate([
            'keywords' => ['required', 'array', 'min:1', 'max:5'],
            'keywords.*' => ['required', 'string', 'min:2', 'max:60'],
            'place' => ['required', 'string', 'min:2', 'max:120'],
            'country' => ['sometimes', 'nullable', 'string', 'size:2', 'alpha'],
            'radius_km' => ['sometimes', 'numeric', 'min:0.5', 'max:25'],
            'sources' => ['sometimes', 'array', 'min:1'],
            'sources.*' => ['string', 'in:'.implode(',', CreateSearch::SOURCES)],
        ]);
        $user = $request->user();
        $limiter = "mcp-search:{$user->id}";
        if (RateLimiter::tooManyAttempts($limiter, self::PER_HOUR)) {
            return Response::error('Search limit reached ('.self::PER_HOUR.' per hour from AI assistants). Try again later.');
        }

        $places = $geocoder->search($in['place'], $in['country'] ?? null);
        $place = collect($places)->firstWhere('scope', 'local');
        if ($place === null) {
            return Response::error($places === []
                ? "Could not find the place \"{$in['place']}\". Try a city or neighbourhood name, optionally with the country."
                : "\"{$in['place']}\" is a whole country or region. Name a city or neighbourhood instead.");
        }

        $params = [
            'keywords' => array_values(array_unique(array_map('trim', $in['keywords']))),
            'lat' => $place['lat'], 'lng' => $place['lng'],
            'radius_km' => (float) ($in['radius_km'] ?? 3),
            'country' => $place['country'] ?: strtoupper((string) ($in['country'] ?? '')),
            'place_label' => $place['label'],
            'sources' => $in['sources'] ?? ['maps', 'osm'],
        ];
        $v = Validator::make(['params' => $params], StoreSearchRequest::leadsRules('params', $user->currentWorkspaceId()));
        if ($v->fails()) {
            return Response::error('Search not started: '.implode(' ', $v->errors()->all()));
        }

        RateLimiter::hit($limiter, 3600);
        $search = $create->handle($user, 'leads', $params);

        return Response::structured(['started' => true, 'search' => LeadPresenter::search($search)]);
    }

    public function schema(JsonSchema $schema): array
    {
        return [
            'keywords' => $schema->array()->items($schema->string())->min(1)->max(5)->required()
                ->description('What the businesses do, 1 to 5 keywords, e.g. ["dentist", "dental clinic"].'),
            'place' => $schema->string()->required()->description('City or neighbourhood to search around, e.g. "Gulberg, Lahore" or "Leeds".'),
            'country' => $schema->string()->description('Two-letter country code to help find the place, e.g. "PK", "GB".'),
            'radius_km' => $schema->number()->min(0.5)->max(25)->description('Search radius around the place (default 3).'),
            'sources' => $schema->array()->items($schema->string()->enum(CreateSearch::SOURCES))
                ->description('Where to look (default Google Maps + OpenStreetMap).'),
        ];
    }
}
