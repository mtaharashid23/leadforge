<?php

namespace App\Http\Controllers\Api\V1;

use App\Actions\CreateSearch;
use App\Http\Controllers\Controller;
use App\Http\Requests\StoreSearchRequest;
use App\Http\Resources\SearchResource;
use App\Models\Business;
use App\Models\Search;
use Illuminate\Database\Eloquent\ModelNotFoundException;
use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\AnonymousResourceCollection;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Response;
use Illuminate\Support\Facades\DB;
use Symfony\Component\HttpFoundation\StreamedResponse;

class SearchController extends Controller
{
    private const STREAM_SECONDS = 25;

    public function index(Request $request): AnonymousResourceCollection
    {
        $workspaceId = $request->user()->currentWorkspaceId();
        $searches = Search::inWorkspace($workspaceId)->latest('id')->paginate(20);

        $counts = Search::inWorkspace($workspaceId)
            ->selectRaw('status, count(*) as n')
            ->groupBy('status')
            ->pluck('n', 'status');
        $stats = ['total' => (int) $counts->sum()];
        foreach (['queued', 'running', 'done', 'failed', 'cancelled'] as $status) {
            $stats[$status] = (int) ($counts[$status] ?? 0);
        }

        return SearchResource::collection($searches)->additional(['meta' => ['stats' => $stats]]);
    }

    public function store(StoreSearchRequest $request, CreateSearch $create): JsonResponse
    {
        $search = $create->handle($request->user(), $request->validated('type'), $request->validated('params'));

        return (new SearchResource($search))->response()->setStatusCode(201);
    }

    public function show(Request $request, int $search): SearchResource
    {
        $s = $this->find($request, $search);
        if ($s->saved_search_id && $s->status === 'done' && $s->viewed_at === null) {
            $s->forceFill(['viewed_at' => now()])->save(); // clears its "new leads" notification
        }

        return new SearchResource($s);
    }

    /**
     * Server-Sent Events: polls the persisted snapshot once a second (spec §23.6), so a reconnect
     * always starts from the latest state. Ends by itself; EventSource reconnects using `retry`.
     */
    public function stream(Request $request, int $search): StreamedResponse
    {
        $search = $this->find($request, $search);
        $request->session()->save(); // never hold the session while streaming

        return response()->stream(function () use ($search) {
            $send = function (string $chunk): void {
                echo $chunk;
                if (! app()->runningUnitTests()) {
                    while (ob_get_level() > 0) {
                        ob_end_flush();
                    }
                    flush();
                }
            };

            $send("retry: 2000\n\n");
            $deadline = microtime(true) + self::STREAM_SECONDS;
            $lastVersion = null;

            while (true) {
                try {
                    $search->refresh();
                } catch (ModelNotFoundException) {
                    $send("event: gone\ndata: {}\n\n"); // deleted mid-stream; the client re-fetches and shows 404

                    break;
                }
                $version = $search->updated_at?->format('U.u').$search->status;

                if ($version !== $lastVersion) {
                    $payload = json_encode((new SearchResource($search))->resolve(), JSON_UNESCAPED_SLASHES);
                    $send("event: progress\ndata: {$payload}\n\n");
                    $lastVersion = $version;
                }

                if ($search->isTerminal() || microtime(true) >= $deadline || connection_aborted()) {
                    break;
                }
                sleep(1);
            }
        }, 200, [
            'Content-Type' => 'text/event-stream',
            'Cache-Control' => 'no-cache',
            'X-Accel-Buffering' => 'no',
        ]);
    }

    /**
     * Delete a search and its run data (jobs, grid cells). Leads that only this search found go too;
     * leads also found by another search stay. A running search simply stops: its jobs disappear and
     * any job a worker is holding fails its lease check on the next write.
     */
    public function destroy(Request $request, int $search): Response
    {
        $search = $this->find($request, $search);

        DB::transaction(function () use ($search) {
            $onlyHere = DB::table('search_business as sb')
                ->where('sb.search_id', $search->id)
                ->whereNotExists(fn ($q) => $q->from('search_business as o')
                    ->whereColumn('o.business_id', 'sb.business_id')->where('o.search_id', '!=', $search->id))
                ->pluck('sb.business_id');
            $search->delete(); // cascades worker_jobs, grid_cells, search_business
            Business::inWorkspace($search->workspace_id)->whereIn('id', $onlyHere)->delete();
        });

        return response()->noContent();
    }

    private function find(Request $request, int $id): Search
    {
        return Search::inWorkspace($request->user()->currentWorkspaceId())->findOrFail($id);
    }
}
