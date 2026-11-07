<?php

use Illuminate\Support\Facades\Route;

// Vue SPA shell. API and Sanctum routes are excluded so unknown /api/* paths 404 as JSON.
Route::view('/{any?}', 'app')->where('any', '^(?!api/|sanctum/|mcp$|up$).*$');
