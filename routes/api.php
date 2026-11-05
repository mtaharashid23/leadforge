<?php

use App\Http\Controllers\Api\V1\AuthController;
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
        Route::get('searches/{search}/stream', [SearchController::class, 'stream'])->middleware('can:searches.view')->whereNumber('search');
    });
});
