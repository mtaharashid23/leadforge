<?php

namespace App\Console\Commands;

use Illuminate\Console\Command;
use Illuminate\Support\Facades\Process;

/**
 * Choose which Geofabrik regions our own Overpass serves, then rebuild it (spec §29.1, worldwide use).
 *
 *   php artisan leadforge:osm-regions                       list loaded regions
 *   php artisan leadforge:osm-regions add asia/gcc-states    add a region and rebuild
 *   php artisan leadforge:osm-regions remove asia/gcc-states
 *   php artisan leadforge:osm-regions rebuild               re-download fresh extracts (monthly refresh)
 *
 * While Overpass rebuilds, workers use the public mirrors. Searches outside every loaded region always do.
 */
class OsmRegions extends Command
{
    protected $signature = 'leadforge:osm-regions {action=list : list|add|remove|set|rebuild} {regions?* : Geofabrik ids, e.g. asia/pakistan}';

    protected $description = 'Manage the OpenStreetMap regions served by the self-hosted Overpass';

    private const DEFAULT = ['asia/pakistan'];

    public function handle(): int
    {
        $current = $this->loaded();
        $given = array_values(array_unique(array_map(fn ($r) => strtolower(trim($r, " /")), $this->argument('regions'))));
        $action = $this->argument('action');

        if ($action === 'list') {
            $this->table(['Region', 'Downloaded'], array_map(fn ($r) => [$r['id'], $r['downloaded_at'] ?? '—'], $this->manifest()));
            if (! $this->manifest()) {
                $this->line('No manifest yet; the server runs its original single extract ('.implode(', ', self::DEFAULT).').');
            }

            return self::SUCCESS;
        }
        foreach ($given as $r) {
            if (! preg_match('#^[a-z0-9\-]+(/[a-z0-9\-]+){0,3}$#', $r)) {
                $this->error("Not a Geofabrik region id: {$r} (example: asia/gcc-states)");

                return self::INVALID;
            }
        }

        $target = match ($action) {
            'add' => array_values(array_unique([...$current, ...$given])),
            'remove' => array_values(array_diff($current, $given)),
            'set' => $given,
            'rebuild' => $current,
            default => null,
        };
        if ($target === null) {
            $this->error('Action must be list, add, remove, set or rebuild.');

            return self::INVALID;
        }
        if (! $target) {
            $this->error('At least one region must stay loaded.');

            return self::INVALID;
        }

        $this->info('Regions: '.implode(', ', $target));
        $steps = [
            'Downloading extracts and borders' => ['docker', 'compose', '--profile', 'worker', 'run', '--rm', 'worker', 'python', 'scripts/osm_regions.py', ...$target],
            'Stopping Overpass' => ['docker', 'compose', '--profile', 'osm', 'stop', 'overpass'],
            'Clearing the old database' => ['docker', 'compose', '--profile', 'osm', 'run', '--rm', '--no-deps', '--entrypoint', 'sh', 'overpass', '-c',
                // init_done is the image's "already built" marker; without removing it no rebuild happens.
                'rm -rf /db/db /db/diffs /db/planet.osm.bz2 /db/replicate_id /db/replicate_id.backup /db/init_done /db/changes.log'],
            'Starting Overpass (it rebuilds from the extracts in the background)' => ['docker', 'compose', '--profile', 'osm', 'up', '-d', 'overpass'],
        ];
        foreach ($steps as $label => $cmd) {
            $this->line("→ {$label}");
            $result = Process::forever()->path(base_path())->run($cmd, fn (string $type, string $out) => $this->output->write($out));
            if ($result->failed()) {
                $this->error("Failed: {$label}");

                return self::FAILURE;
            }
        }
        $this->info('Done. Overpass is importing; follow it with: docker compose logs -f overpass');

        return self::SUCCESS;
    }

    /** @return list<array{id: string, downloaded_at?: string}> */
    private function manifest(): array
    {
        $path = base_path('workers/data/osm/regions.json');

        return is_file($path) ? (json_decode((string) file_get_contents($path), true)['regions'] ?? []) : [];
    }

    /** @return list<string> */
    private function loaded(): array
    {
        $ids = array_column($this->manifest(), 'id');

        return $ids ?: self::DEFAULT;
    }
}
