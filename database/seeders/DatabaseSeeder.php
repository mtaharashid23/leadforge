<?php

namespace Database\Seeders;

use App\Models\Membership;
use App\Models\User;
use App\Models\Workspace;
use Illuminate\Database\Seeder;

class DatabaseSeeder extends Seeder
{
    /**
     * Dev-only accounts. Password comes from SEED_ADMIN_PASSWORD (defaults to "password").
     * Never run this seeder against production.
     */
    public function run(): void
    {
        if (app()->environment('production')) {
            $this->command?->error('DatabaseSeeder is dev-only; refusing to run in production.');

            return;
        }

        $password = env('SEED_ADMIN_PASSWORD', 'password');
        $workspace = Workspace::firstOrCreate(['name' => 'Default']);

        foreach (['admin@leadforge.test' => ['Admin', 'owner'], 'viewer@leadforge.test' => ['Viewer', 'viewer']] as $email => [$name, $role]) {
            $user = User::firstOrCreate(['email' => $email], ['name' => $name, 'password' => $password]);
            Membership::firstOrCreate(['user_id' => $user->id, 'workspace_id' => $workspace->id], ['role' => $role]);
            $user->forceFill(['current_workspace_id' => $workspace->id])->save();
        }
    }
}
