<?php

use App\Http\Controllers\Api\V1\AiStatusController;
use App\Http\Controllers\Api\V1\AuthController;
use App\Http\Controllers\Api\V1\CoverageController;
use App\Http\Controllers\Api\V1\DuplicateController;
use App\Http\Controllers\Api\V1\ExportController;
use App\Http\Controllers\Api\V1\FeedbackController;
use App\Http\Controllers\Api\V1\GeocodeController;
use App\Http\Controllers\Api\V1\IntegrationController;
use App\Http\Controllers\Api\V1\LeadController;
use App\Http\Controllers\Api\V1\McpTokenController;
use App\Http\Controllers\Api\V1\PipelineController;
use App\Http\Controllers\Api\V1\ProfileController;
use App\Http\Controllers\Api\V1\SavedSearchController;
use App\Http\Controllers\Api\V1\SearchController;
use Illuminate\Support\Facades\Route;

Route::prefix('v1')->group(function () {
    Route::post('auth/login', [AuthController::class, 'login'])->middleware('throttle:10,1');

    Route::middleware(['auth:sanctum', \App\Http\Middleware\RejectAccessTokens::class])->group(function () {
        Route::get('auth/me', [AuthController::class, 'me']);
        Route::post('auth/logout', [AuthController::class, 'logout']);

        Route::get('searches', [SearchController::class, 'index'])->middleware('can:searches.view');
        Route::post('searches', [SearchController::class, 'store'])->middleware(['can:searches.run', 'throttle:30,1']);
        Route::get('searches/{search}', [SearchController::class, 'show'])->middleware('can:searches.view')->whereNumber('search');
        Route::delete('searches/{search}', [SearchController::class, 'destroy'])->middleware('can:leads.delete')->whereNumber('search');
        Route::get('searches/{search}/stream', [SearchController::class, 'stream'])->middleware('can:searches.view')->whereNumber('search');
        Route::get('searches/{search}/leads', [LeadController::class, 'index'])->middleware('can:leads.view')->whereNumber('search');
        Route::get('searches/{search}/export', ExportController::class)->middleware(['can:exports.run', 'throttle:20,1'])->whereNumber('search');

        Route::post('leads/{lead}/icebreaker', [LeadController::class, 'icebreaker'])->middleware(['can:leads.edit', 'throttle:30,1'])->whereNumber('lead');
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

        Route::get('profiles', [ProfileController::class, 'index'])->middleware('can:searches.view');
        Route::get('profiles/{profile}', [ProfileController::class, 'show'])->middleware('can:searches.view')->whereNumber('profile');
        Route::post('profiles', [ProfileController::class, 'store'])->middleware('can:profiles.manage');
        Route::put('profiles/{profile}', [ProfileController::class, 'update'])->middleware('can:profiles.manage')->whereNumber('profile');
        Route::delete('profiles/{profile}', [ProfileController::class, 'destroy'])->middleware('can:profiles.manage')->whereNumber('profile');
        Route::post('profiles/{profile}/suggest', [ProfileController::class, 'suggest'])->middleware(['can:profiles.manage', 'throttle:20,1'])->whereNumber('profile');
        Route::get('ai/status', AiStatusController::class)->middleware('can:searches.view');
        Route::put('leads/{lead}/feedback', [FeedbackController::class, 'store'])->middleware('can:leads.edit')->whereNumber('lead');
        Route::delete('leads/{lead}/feedback', [FeedbackController::class, 'destroy'])->middleware('can:leads.edit')->whereNumber('lead');
        Route::get('feedback/summary', [FeedbackController::class, 'summary'])->middleware('can:leads.view');
        Route::get('pipeline', PipelineController::class)->middleware('can:leads.view');
        Route::get('saved-searches', [SavedSearchController::class, 'index'])->middleware('can:searches.view');
        Route::post('saved-searches', [SavedSearchController::class, 'store'])->middleware(['can:searches.run', 'throttle:30,1']);
        Route::patch('saved-searches/{saved}', [SavedSearchController::class, 'update'])->middleware('can:searches.run')->whereNumber('saved');
        Route::post('saved-searches/{saved}/run', [SavedSearchController::class, 'runNow'])->middleware(['can:searches.run', 'throttle:10,1'])->whereNumber('saved');
        Route::delete('saved-searches/{saved}', [SavedSearchController::class, 'destroy'])->middleware('can:searches.run')->whereNumber('saved');
        Route::get('notifications', [SavedSearchController::class, 'notifications'])->middleware('can:searches.view');
        Route::post('notifications/seen', [SavedSearchController::class, 'seen'])->middleware('can:leads.view');
        Route::get('mcp/tokens', [McpTokenController::class, 'index'])->middleware('can:exports.run');
        Route::post('mcp/tokens', [McpTokenController::class, 'store'])->middleware(['can:exports.run', 'throttle:10,1']);
        Route::delete('mcp/tokens/{token}', [McpTokenController::class, 'destroy'])->middleware('can:exports.run')->whereNumber('token');
        Route::get('integrations', [IntegrationController::class, 'index'])->middleware('can:exports.run');
        Route::post('integrations', [IntegrationController::class, 'store'])->middleware('can:settings.manage');
        Route::patch('integrations/{integration}', [IntegrationController::class, 'update'])->middleware('can:settings.manage')->whereNumber('integration');
        Route::delete('integrations/{integration}', [IntegrationController::class, 'destroy'])->middleware('can:settings.manage')->whereNumber('integration');
        Route::post('integrations/{integration}/test', [IntegrationController::class, 'test'])->middleware(['can:settings.manage', 'throttle:10,1'])->whereNumber('integration');
        Route::post('searches/{search}/push', [IntegrationController::class, 'push'])->middleware(['can:exports.run', 'throttle:10,1'])->whereNumber('search');

        Route::get('geocode', GeocodeController::class)->middleware(['can:searches.run', 'throttle:20,1']);
    });
});
