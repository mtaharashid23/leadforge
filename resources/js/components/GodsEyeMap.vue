<script setup>
import 'maplibre-gl/dist/maplibre-gl.css';
import { PhArrowCounterClockwise, PhCube, PhGlobeHemisphereEast, PhMapTrifold } from '@phosphor-icons/vue';
import * as maplibregl from 'maplibre-gl';
import maplibreWorkerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url';
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useTheme } from '../composables/useTheme';

/**
 * "God's eye" area map — zero cost, no API keys:
 *  - MapLibre GL globe projection with atmosphere, a cinematic fly-in, tilt + rotation;
 *  - Esri World Imagery satellite (keyless, attribution required);
 *  - OpenFreeMap vector labels (forced to English/Latin) and 3D building extrusions (OSM data);
 *  - AWS Terrain Tiles (terrarium DEM, public dataset) for real relief.
 * Inspired by bilawalsidhu/gods-eye-view (MIT): camera choreography and HUD idea, not its code.
 */
const props = defineProps({
    lat: { type: Number, required: true },
    lng: { type: Number, required: true },
    radiusKm: { type: Number, required: true },
});
const emit = defineEmits(['pick']);

maplibregl.setWorkerUrl(maplibreWorkerUrl); // the worker isn't next to the bundled module

const el = ref(null);
const error = ref('');
const mode = ref('satellite'); // 'satellite' | 'map'
const tilted = ref(true);
const hud = ref({ lat: props.lat, lng: props.lng, altKm: 0, bearing: 0, pitch: 0 });
const { dark } = useTheme();
const utc = ref('');
let map, marker, resizer, clock, baseLayers = [], frame = 0, introDone = false;

function tick() {
    if (document.hidden) return;
    utc.value = new Date().toISOString().slice(11, 19) + 'Z';
}

const STYLE = (isDark) => `https://tiles.openfreemap.org/styles/${isDark ? 'dark' : 'positron'}`;
const LABEL = ['coalesce', ['get', 'name:en'], ['get', 'name:latin'], ['get', 'name_en'], ['get', 'name']];
const EMBER = '#e47c47';
const TILT = 58;
const CUBIC = (t) => (t < 0.5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2); // gods-eye-view director easing
const ESRI = 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}';
const ESRI_CREDIT = 'Imagery &copy; Esri, Maxar, Earthstar Geographics, and the GIS User Community';
const DEM = 'https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png';

// Satellite always sits under the dark label style (light text, dark halos); map mode follows the theme.
const styleUrl = computed(() => STYLE(mode.value === 'satellite' || dark.value));

function circle(lat, lng, km, steps = 96) {
    const dLat = km / 110.574;
    const dLng = km / (111.32 * Math.cos((lat * Math.PI) / 180));
    const ring = Array.from({ length: steps + 1 }, (_, i) => {
        const t = (i / steps) * 2 * Math.PI;
        return [lng + dLng * Math.cos(t), lat + dLat * Math.sin(t)];
    });
    return { type: 'Feature', geometry: { type: 'Polygon', coordinates: [ring] }, properties: {} };
}

function bounds() {
    const dLat = props.radiusKm / 110.574;
    const dLng = props.radiusKm / (111.32 * Math.cos((props.lat * Math.PI) / 180));
    return [[props.lng - dLng, props.lat - dLat], [props.lng + dLng, props.lat + dLat]];
}

function decorate() {
    const style = map.getStyle();
    baseLayers = style.layers.map((l) => ({ id: l.id, type: l.type }));
    const darkStyle = styleUrl.value.endsWith('/dark');
    for (const l of style.layers) {
        if (l.type === 'symbol' && map.getLayoutProperty(l.id, 'text-field') !== undefined) {
            map.setLayoutProperty(l.id, 'text-field', LABEL);
            if (darkStyle) {
                // Readable over satellite imagery: bright text, strong dark halo.
                map.setPaintProperty(l.id, 'text-color', '#f1f1f3');
                map.setPaintProperty(l.id, 'text-halo-color', 'rgba(5,7,10,0.9)');
                map.setPaintProperty(l.id, 'text-halo-width', 1.6);
                map.setPaintProperty(l.id, 'text-halo-blur', 0.4);
            }
        }
        if (l.type === 'fill' && l['source-layer'] === 'building') map.setLayoutProperty(l.id, 'visibility', 'none'); // replaced by 3D
    }
    const firstSymbol = style.layers.find((l) => l.type === 'symbol')?.id;

    map.addSource('sat', { type: 'raster', tiles: [ESRI], tileSize: 256, maxzoom: 19, attribution: ESRI_CREDIT });
    map.addLayer({ id: 'sat', type: 'raster', source: 'sat', paint: { 'raster-saturation': -0.2, 'raster-contrast': 0.08, 'raster-brightness-max': 0.92, 'raster-fade-duration': 250 } }, firstSymbol);

    map.addLayer({
        id: 'buildings-3d', type: 'fill-extrusion', source: 'openmaptiles', 'source-layer': 'building', minzoom: 13.5,
        paint: {
            'fill-extrusion-color': ['interpolate', ['linear'], ['coalesce', ['get', 'render_height'], 0], 0, '#3a3a42', 60, '#6c6c75', 160, EMBER],
            'fill-extrusion-height': ['interpolate', ['linear'], ['zoom'], 13.5, 0, 15, ['coalesce', ['get', 'render_height'], 6]],
            'fill-extrusion-base': ['coalesce', ['get', 'render_min_height'], 0],
            'fill-extrusion-opacity': 0.72,
        },
    }, firstSymbol);

    map.addSource('area', { type: 'geojson', data: circle(props.lat, props.lng, props.radiusKm) });
    map.addLayer({ id: 'area-fill', type: 'fill', source: 'area', paint: { 'fill-color': EMBER, 'fill-opacity': 0.1 } });
    map.addLayer({ id: 'area-glow', type: 'line', source: 'area', paint: { 'line-color': EMBER, 'line-width': 7, 'line-blur': 6, 'line-opacity': 0.45 } });
    map.addLayer({ id: 'area-line', type: 'line', source: 'area', paint: { 'line-color': '#f4c7a9', 'line-width': 1.4, 'line-dasharray': [3, 2] } });

    try {
        map.addSource('dem', { type: 'raster-dem', tiles: [DEM], encoding: 'terrarium', tileSize: 256, maxzoom: 14, attribution: 'Terrain: AWS Terrain Tiles (Mapzen, USGS, SRTM)' });
        map.setTerrain({ source: 'dem', exaggeration: 1.25 });
    } catch {
        /* terrain is a nice-to-have */
    }
    map.setProjection({ type: 'globe' });
    map.setSky({
        'sky-color': '#0b1220', 'horizon-color': '#3a2418', 'fog-color': '#0c0c0f',
        'sky-horizon-blend': 0.55, 'horizon-fog-blend': 0.6, 'fog-ground-blend': 0.55,
        'atmosphere-blend': ['interpolate', ['linear'], ['zoom'], 0, 1, 6, 0.8, 10, 0],
    });
    applyMode();
}

function applyMode() {
    const sat = mode.value === 'satellite';
    for (const l of baseLayers) {
        if (l.type === 'symbol' || map.getLayer(l.id) === undefined) continue;
        if (l.type === 'fill' && map.getLayoutProperty(l.id, 'visibility') === 'none' && !sat) continue;
        map.setLayoutProperty(l.id, 'visibility', sat ? 'none' : 'visible');
    }
    for (const l of map.getStyle().layers) {
        if (l.type === 'fill' && l['source-layer'] === 'building') map.setLayoutProperty(l.id, 'visibility', 'none');
    }
    if (map.getLayer('sat')) map.setLayoutProperty('sat', 'visibility', sat ? 'visible' : 'none');
}

function readHud() {
    if (frame) return;
    frame = requestAnimationFrame(() => {
        frame = 0;
        const c = map.getCenter();
        const mpp = (156543.03392 * Math.cos((c.lat * Math.PI) / 180)) / 2 ** map.getZoom();
        hud.value = { lat: c.lat, lng: c.lng, altKm: (mpp * el.value.clientHeight) / 1000, bearing: map.getBearing(), pitch: map.getPitch() };
    });
}

function frameArea(duration = 1200) {
    const cam = map.cameraForBounds(bounds(), { padding: 40 });
    if (!cam) return;
    map.easeTo({ ...cam, pitch: tilted.value ? TILT : 0, bearing: tilted.value ? map.getBearing() || 15 : 0, duration, easing: CUBIC });
}

function intro() {
    // God's-eye choreography: whole globe, then a 4 s cubic dive to the area with tilt and heading.
    const cam = map.cameraForBounds(bounds(), { padding: 40 });
    if (!cam) return;
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    map.flyTo({ ...cam, pitch: TILT, bearing: 15, duration: reduce ? 0 : 4200, curve: 1.6, easing: CUBIC, essential: true });
    introDone = true;
}

onMounted(() => {
    const pin = document.createElement('span');
    pin.className = 'lf-pin';
    try {
        map = new maplibregl.Map({
            container: el.value,
            style: styleUrl.value,
            center: [props.lng, props.lat],
            zoom: 1.4,
            pitch: 0,
            maxPitch: 75,
            attributionControl: { compact: true },
            cooperativeGestures: true,
        });
    } catch {
        error.value = 'The 3D map could not start in this browser. Place search still works.';
        return;
    }
    marker = new maplibregl.Marker({ element: pin }).setLngLat([props.lng, props.lat]).addTo(map);
    map.on('style.load', () => {
        decorate();
        if (introDone) frameArea(0);
    });
    map.once('load', () => {
        map.getContainer().querySelector('.maplibregl-ctrl-attrib')?.classList.remove('maplibregl-compact-show');
        setTimeout(intro, 350);
    });
    map.on('move', readHud);
    map.on('click', (e) => emit('pick', { lat: +e.lngLat.lat.toFixed(6), lng: +e.lngLat.lng.toFixed(6) }));
    map.on('error', (e) => {
        const msg = e?.error?.message ?? '';
        if (e?.error?.status >= 500 || /Failed to fetch/.test(msg)) error.value = 'Some map tiles could not load. The search area is still the circle you set.';
    });
    resizer = new ResizeObserver(() => map.resize());
    resizer.observe(el.value);
    tick();
    clock = setInterval(tick, 1000);
});

onBeforeUnmount(() => {
    clearInterval(clock);
    cancelAnimationFrame(frame);
    resizer?.disconnect();
    map?.remove();
});

watch(() => [props.lat, props.lng, props.radiusKm], ([lat, lng], old) => {
    if (!map?.getSource('area')) return;
    map.getSource('area').setData(circle(lat, lng, props.radiusKm));
    marker.setLngLat([lng, lat]);
    if (introDone) frameArea(old && (old[0] !== lat || old[1] !== lng) ? 1800 : 600);
});
watch(styleUrl, (url) => map?.setStyle(url));
watch(mode, () => map?.isStyleLoaded() && applyMode());

function toggleTilt() {
    tilted.value = !tilted.value;
    map.easeTo({ pitch: tilted.value ? TILT : 0, bearing: tilted.value ? 15 : 0, duration: 900 });
}
function reset() {
    tilted.value = true;
    map.flyTo({ center: [props.lng, props.lat], zoom: 1.6, pitch: 0, bearing: 0, duration: 1400 });
    setTimeout(() => frameArea(2600), 1500);
}

const fmt = (v, pos, neg) => `${Math.abs(v).toFixed(4)}°${v >= 0 ? pos : neg}`;
const altLabel = computed(() => (hud.value.altKm >= 100 ? `${Math.round(hud.value.altKm).toLocaleString()} km` : `${hud.value.altKm.toFixed(1)} km`));
</script>

<template>
    <div class="lf-eye relative overflow-hidden rounded-2xl ring-1 ring-black/5 dark:ring-white/10" :class="mode === 'satellite' && 'lf-eye--sat'">
        <div ref="el" class="h-80 w-full sm:h-[26rem]" aria-label="3D map: click to move the search centre" />

        <!-- HUD (decorative; pointer-events off so the map stays usable) -->
        <div class="lf-eye-hud pointer-events-none absolute inset-0" aria-hidden="true">
            <span class="lf-bracket left-3 top-3 border-l border-t" />
            <span class="lf-bracket right-3 top-3 border-r border-t" />
            <span class="lf-bracket bottom-3 left-3 border-b border-l" />
            <span class="lf-bracket bottom-3 right-3 border-b border-r" />
            <div class="lf-hud-text absolute left-5 top-4 flex items-center gap-2.5 font-mono text-[10px] uppercase tracking-[0.2em] text-white/85">
                <span class="lf-rec flex items-center gap-1.5"><span class="h-1.5 w-1.5 rounded-full bg-[#ff3b30]" />Rec</span>
                <span class="hidden sm:inline">{{ mode === 'satellite' ? 'Orbital view' : 'Map view' }}</span>
                <span class="tabular hidden text-white/60 md:inline">{{ utc }}</span>
            </div>
            <div class="lf-hud-text tabular absolute bottom-4 left-5 space-y-0.5 font-mono text-[10px] uppercase leading-tight tracking-[0.08em] text-white/80">
                <p>{{ fmt(hud.lat, 'N', 'S') }} · {{ fmt(hud.lng, 'E', 'W') }}</p>
                <p class="hidden sm:block">ALT {{ altLabel }} · HDG {{ Math.round((hud.bearing + 360) % 360) }}° · TILT {{ Math.round(hud.pitch) }}°</p>
            </div>
        </div>

        <!-- Controls -->
        <div class="absolute right-3 top-3 flex flex-col items-end gap-2">
            <div class="flex overflow-hidden rounded-full bg-black/55 p-0.5 text-[11px] text-white/80 ring-1 ring-white/10 backdrop-blur-md" role="group" aria-label="Map style">
                <button type="button" class="flex items-center gap-1.5 rounded-full px-2.5 py-1.5 transition-colors" :class="mode === 'satellite' ? 'bg-white/15 text-white' : 'hover:text-white'" :aria-pressed="mode === 'satellite'" @click="mode = 'satellite'">
                    <PhGlobeHemisphereEast :size="14" weight="light" /> Satellite
                </button>
                <button type="button" class="flex items-center gap-1.5 rounded-full px-2.5 py-1.5 transition-colors" :class="mode === 'map' ? 'bg-white/15 text-white' : 'hover:text-white'" :aria-pressed="mode === 'map'" @click="mode = 'map'">
                    <PhMapTrifold :size="14" weight="light" /> Map
                </button>
            </div>
            <div class="flex gap-1.5">
                <button type="button" class="lf-eye-btn" :aria-pressed="tilted" :title="tilted ? 'Flat view' : '3D view'" :aria-label="tilted ? 'Switch to flat view' : 'Switch to 3D view'" @click="toggleTilt"><PhCube :size="15" weight="light" /></button>
                <button type="button" class="lf-eye-btn" title="Reset view" aria-label="Reset view" @click="reset"><PhArrowCounterClockwise :size="15" weight="light" /></button>
            </div>
        </div>

        <p v-if="error" class="absolute inset-x-3 bottom-12 rounded-xl bg-amber-500/20 px-3 py-2 text-xs text-amber-100 backdrop-blur" role="status">{{ error }}</p>
    </div>
</template>

<style>
.lf-eye {
    /* Deep-space backdrop seen around the globe (the map canvas is transparent off-globe):
       a faint Milky Way band plus three layers of procedural stars. */
    background:
        radial-gradient(1px 1px at 12% 18%, rgb(255 255 255 / 0.9), transparent 60%),
        radial-gradient(1px 1px at 78% 32%, rgb(255 255 255 / 0.8), transparent 60%),
        radial-gradient(1.5px 1.5px at 44% 72%, rgb(255 240 220 / 0.9), transparent 60%),
        radial-gradient(1px 1px at 88% 82%, rgb(220 230 255 / 0.8), transparent 60%),
        radial-gradient(1px 1px at 26% 88%, rgb(255 255 255 / 0.7), transparent 60%),
        radial-gradient(1.2px 1.2px at 62% 12%, rgb(255 255 255 / 0.85), transparent 60%),
        radial-gradient(0.8px 0.8px at 6% 52%, rgb(255 255 255 / 0.6), transparent 60%),
        radial-gradient(0.8px 0.8px at 95% 58%, rgb(255 255 255 / 0.6), transparent 60%),
        radial-gradient(60% 18% at 50% 50%, rgb(150 130 190 / 0.10), transparent 70%),
        radial-gradient(1px 1px, rgb(255 255 255 / 0.35) 50%, transparent 51%) 0 0 / 37px 41px,
        radial-gradient(1px 1px, rgb(255 255 255 / 0.22) 50%, transparent 51%) 11px 19px / 53px 59px,
        radial-gradient(120% 90% at 50% 40%, #0b1020 0%, #05070a 70%);
}
.lf-hud-text { text-shadow: 0 0 4px rgb(228 124 71 / 0.55), 0 1px 2px rgb(0 0 0 / 0.85); }
.lf-rec > span { animation: lf-rec-blink 1.6s steps(1, end) infinite; }
@keyframes lf-rec-blink { 50% { opacity: 0.15; } }
.lf-eye--sat canvas { filter: contrast(1.06) saturate(1.08); } /* light sharpen (gods-eye-view default ~49%) */
@media (prefers-reduced-motion: reduce) { .lf-rec > span { animation: none; } }
.lf-eye-hud::before {
    /* faint scanlines + vignette for the orbital look */
    content: '';
    position: absolute;
    inset: 0;
    background:
        repeating-linear-gradient(to bottom, rgb(255 255 255 / 0.025) 0 1px, transparent 1px 4px),
        radial-gradient(120% 90% at 50% 50%, transparent 55%, rgb(0 0 0 / 0.45) 100%);
}
.lf-bracket { position: absolute; width: 18px; height: 18px; border-color: rgb(244 199 169 / 0.55); }
.lf-eye-btn {
    display: flex; height: 2rem; width: 2rem; align-items: center; justify-content: center; border-radius: 999px;
    background: rgb(0 0 0 / 0.55); color: rgb(255 255 255 / 0.8); box-shadow: 0 0 0 1px rgb(255 255 255 / 0.1);
    backdrop-filter: blur(12px); transition: color 200ms, background-color 200ms;
}
.lf-eye-btn:hover, .lf-eye-btn[aria-pressed='true'] { color: #fff; background: rgb(217 98 44 / 0.55); }
.lf-pin {
    display: block; width: 16px; height: 16px; border-radius: 999px; background: #e47c47; border: 2px solid #fff;
    box-shadow: 0 0 0 5px rgb(228 124 71 / 0.25), 0 0 18px rgb(228 124 71 / 0.8);
}
.lf-eye .maplibregl-ctrl-attrib { font-size: 10px; background: rgb(5 7 10 / 0.7) !important; color: #8b8b94; }
.lf-eye .maplibregl-ctrl-attrib a { color: #eca275; }
.lf-eye .maplibregl-ctrl-attrib-button { filter: invert(1); }
.lf-eye .maplibregl-cooperative-gesture-screen { font-size: 13px; }
</style>
