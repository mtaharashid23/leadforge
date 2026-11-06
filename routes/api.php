<?php

use App\Http\Controllers\Api\V1\AuthController;
use App\Http\Controllers\Api\V1\CoverageController;
use App\Http\Controllers\Api\V1\DuplicateController;
use App\Http\Controllers\Api\V1\ExportController;
use App\Http\Controllers\Api\V1\GeocodeController;
use App\Http\Controllers\Api\V1\LeadController;
use App\Http\Controllers\Api\V1\SearchController;
use Illuminate\Support\Facades\Route;

Route::prefix('v1')->group(function () {
    Route::post('auth/login', [AuthController::class, 'login'])->middleware('throttle:10,1');

    Route::middleware('auth:sanctum')->group(function () {
        Route::get('auth/me', [AuthController::class, 'me']);
        Route::post('auth/logout', [AuthController::class, 'logout']);

        Route::get('searches', [SearchController::class, 'index'])->middleware('can:searches.view');
        Route::post('searches', [SearchController::class, 'store'])->middleware(['can:searches.run', 'throttle:30,1']);
        Route::get('searches/{search}', [SearchController::class, 'show'])->middleware('can:searches.view')->whereNumber('search');
        Route::delete('searches/{search}', [SearchController::class, 'destroy'])->middleware('can:leads.delete')->whereNumber('search');
        Route::get('searches/{search}/stream', [SearchController::class, 'stream'])->middleware('can:searches.view')->whereNumber('search');
        Route::get('searches/{search}/leads', [LeadController::class, 'index'])->middleware('can:leads.view')->whereNumber('search');
        Route::get('searches/{search}/export', ExportController::class)->middleware(['can:exports.run', 'throttle:20,1'])->whereNumber('search');

        Route::post('leads/full-details', [LeadController::class, 'fullDetails'])->middleware(['can:searches.run', 'throttle:10,1']);
        Route::get('leads/{lead}', [LeadController::class, 'show'])->middleware('can:leads.view')->whereNumber('lead')->name('leads.show');
        Route::patch('leads/{lead}', [LeadController::class, 'update'])->middleware('can:leads.edit')->whereNumber('lead');
        Route::delete('leads/{lead}', [LeadController::class, 'destroy'])->middleware('can:leads.delete')->whereNumber('lead');
        Route::post('leads/{lead}/suppress', [LeadController::class, 'suppress'])->middleware('can:compliance.manage')->whereNumber('lead');

        Route::get('searches/{search}/coverage', CoverageController::class)->middleware('can:leads.view')->whereNumber('search');
        Route::get('searches/{search}/duplicates',[DuplicateController::class, 'index'])->middleware('can:leads.view')->whereNumber('search');
        Route::post('duplicates/{candidate}/merge', [DuplicateController::class, 'merge'])->middleware('can:leads.edit')->whereNumber('candidate');
        Route::post('duplicates/{candidate}/reject', [DuplicateController::class, 'reject'])->middleware('can:leads.edit')->whereNumber('candidate');
        Route::post('merges/{merge}/undo', [DuplicateController::class, 'undo'])->middleware('can:leads.edit')->whereNumber('merge');

        Route::get('geocode', GeocodeController::class)->middleware(['can:searches.run', 'throttle:20,1']);
    });
});
