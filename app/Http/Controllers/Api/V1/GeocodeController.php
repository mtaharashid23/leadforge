<?php

namespace App\Http\Controllers\Api\V1;

use App\Http\Controllers\Controller;
use App\Support\Geocoder;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;

/** Place-name search for the area picker (see App\Support\Geocoder for the provider chain and caching). */
class GeocodeController extends Controller
{
    public function __invoke(Request $request, Geocoder $geocoder): JsonResponse
    {
        $data = $request->validate([
            'q' => ['required', 'string', 'min:2', 'max:120'],
            'country' => ['sometimes', 'nullable', 'string', 'size:2', 'alpha'],
            'lat' => ['sometimes', 'nullable', 'numeric', 'between:-90,90'],
            'lng' => ['sometimes', 'nullable', 'numeric', 'between:-180,180'],
        ]);
        $bias = isset($data['lat'], $data['lng']) ? [(float) $data['lat'], (float) $data['lng']] : null;

        return response()->json(['data' => $geocoder->search($data['q'], $data['country'] ?? null, $bias)]);
    }
}
