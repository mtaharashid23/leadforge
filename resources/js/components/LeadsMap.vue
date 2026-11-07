<script setup>
import 'maplibre-gl/dist/maplibre-gl.css';
import { PhMapTrifold } from '@phosphor-icons/vue';
import * as maplibregl from 'maplibre-gl';
import maplibreWorkerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url';
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { http } from '../api/http';
import { useTheme } from '../composables/useTheme';

/**
 * Search map: lead pins coloured by tier and the coverage cells coloured by band (spec §4.3, §23.2).
 * Coverage is an indicator: "insufficient" cells mean the sources did not overlap enough to estimate.
 */
const props = defineProps({
    searchId: { type: Number, required: true },
    refreshKey: { type: [Number, String], default: 0 },
});
const emit = defineEmits(['open']);

maplibregl.setWorkerUrl(maplibreWorkerUrl);

const { dark } = useTheme();
const el = ref(null);
const data = ref(null);
const error = ref('');
const loading = ref(true);
let map = null;
let popup = null;
let resizer = null;

const STYLE = (isDark) => `https://tiles.openfreemap.org/styles/${isDark ? 'dark' : 'positron'}`;
const LABEL = ['coalesce', ['get', 'name:en'], ['get', 'name:latin'], ['get', 'name_en'], ['get', 'name']];
const BAND = {
    high: { color: '#22a06b', label: 'High', hint: 'sources overlap well; most businesses likely found' },
    medium: { color: '#d9a21b', label: 'Medium', hint: 'some businesses probably missed' },
    low: { color: '#d9622c', label: 'Low', hint: 'many businesses probably missed' },
    insufficient: { color: '#8b8b94', label: 'Not enough data', hint: 'too little overlap between sources to estimate' },
    empty: { color: '#8b8b94', label: 'Nothing found', hint: 'no business found in this cell' },
};
const TIER_COLOR = { strong: '#d9622c', promising: '#e8925a', plausible: '#a1a1aa', low: '#6b6b74' };
const summary = computed(() => data.value?.summary ?? null);
const SOURCE = { maps: 'Google Maps', osm: 'OpenStreetMap', fsq: 'Foursquare', commoncrawl: 'Common Crawl' };

function square(c) {
    const dLat = c.size_m / 2 / 111320;
    const dLng = c.size_m / 2 / (111320 * Math.cos((c.lat * Math.PI) / 180));
    return [[[c.lng - dLng, c.lat - dLat], [c.lng + dLng, c.lat - dLat], [c.lng + dLng, c.lat + dLat], [c.lng - dLng, c.lat + dLat], [c.lng - dLng, c.lat - dLat]]];
}

const cellsGeo = () => ({
    type: 'FeatureCollection',
    features: (data.value?.cells ?? []).map((c, i) => ({
        type: 'Feature', id: i,
        properties: { band: c.band, color: BAND[c.band]?.color ?? '#8b8b94', found: c.found, coverage: c.coverage ?? -1, estimate: c.estimate ?? -1, by: JSON.stringify(c.by_source) },
        geometry: { type: 'Polygon', coordinates: square(c) },
    })),
});
const pointsGeo = () => ({
    type: 'FeatureCollection',
    features: (data.value?.points ?? []).map((p) => ({
        type: 'Feature',
        properties: { id: p.id, name: p.name, score: p.score, color: TIER_COLOR[p.tier] ?? '#a1a1aa' },
        geometry: { type: 'Point', coordinates: [p.lng, p.lat] },
    })),
});

function englishLabels() {
    for (const l of map.getStyle().layers ?? []) {
        if (l.type === 'symbol' && map.getLayoutProperty(l.id, 'text-field') !== undefined) map.setLayoutProperty(l.id, 'text-field', LABEL);
    }
}

function addLayers() {
    if (!map || !data.value) return;
    englishLabels();
    for (const [id, geo] of [['cells', cellsGeo()], ['leads', pointsGeo()]]) {
        if (map.getSource(id)) map.getSource(id).setData(geo);
        else map.addSource(id, { type: 'geojson', data: geo });
    }
    if (!map.getLayer('cells-fill')) {
        map.addLayer({ id: 'cells-fill', type: 'fill', source: 'cells', paint: { 'fill-color': ['get', 'color'], 'fill-opacity': ['match', ['get', 'band'], 'empty', 0.02, 'insufficient', 0.06, 0.16] } });
        map.addLayer({ id: 'cells-line', type: 'line', source: 'cells', paint: { 'line-color': ['get', 'color'], 'line-opacity': 0.55, 'line-width': 1 } });
        map.addLayer({
            id: 'leads-dot', type: 'circle', source: 'leads',
            paint: {
                'circle-radius': ['interpolate', ['linear'], ['zoom'], 11, 3, 15, 6.5],
                'circle-color': ['get', 'color'],
                'circle-stroke-color': dark.value ? '#0a0a0d' : '#ffffff',
                'circle-stroke-width': 1.2,
            },
        });
    }
}

function fit() {
    const c = data.value?.center;
    if (!map || !c?.lat) return;
    const dLat = c.radius_km / 111.32;
    const dLng = c.radius_km / (111.32 * Math.cos((c.lat * Math.PI) / 180));
    map.fitBounds([[c.lng - dLng, c.lat - dLat], [c.lng + dLng, c.lat + dLat]], { padding: 24, duration: 0 });
}

function esc(s) {
    return String(s).replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch]);
}

async function load() {
    try {
        const res = await http.get(`/searches/${props.searchId}/coverage`);
        const first = !data.value;
        data.value = res.data.data;
        error.value = '';
        if (map?.isStyleLoaded()) addLayers();
        if (first) fit();
    } catch {
        error.value = 'Could not load the map data.';
    } finally {
        loading.value = false;
    }
}

onMounted(() => {
    try {
        map = new maplibregl.Map({ container: el.value, style: STYLE(dark.value), center: [74.35, 31.52], zoom: 11, attributionControl: { compact: true }, cooperativeGestures: true });
    } catch {
        error.value = 'The map could not start in this browser.';
        return;
    }
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right');
    map.on('style.load', () => { addLayers(); fit(); });
    map.on('click', 'leads-dot', (e) => {
        const f = e.features?.[0];
        if (!f) return;
        popup?.remove();
        const box = document.createElement('div');
        box.className = 'lf-pop';
        box.innerHTML = `<p class="lf-pop-name">${esc(f.properties.name)}</p><p class="lf-pop-meta">Score ${esc(f.properties.score)}</p><button type="button" class="lf-pop-btn">Open lead</button>`;
        box.querySelector('button').addEventListener('click', () => emit('open', Number(f.properties.id)));
        popup = new maplibregl.Popup({ closeButton: false, offset: 10 }).setLngLat(e.lngLat).setDOMContent(box).addTo(map);
    });
    map.on('click', 'cells-fill', (e) => {
        if (map.queryRenderedFeatures(e.point, { layers: ['leads-dot'] }).length) return;
        const f = e.features?.[0];
        if (!f) return;
        const p = f.properties;
        const by = Object.entries(JSON.parse(p.by || '{}')).map(([k, v]) => `${k === 'google_maps' ? 'Maps' : k === 'osm' ? 'OSM' : k.toUpperCase()} ${v}`).join(' · ');
        const band = BAND[p.band] ?? BAND.insufficient;
        popup?.remove();
        popup = new maplibregl.Popup({ closeButton: false, offset: 4 }).setLngLat(e.lngLat)
            .setHTML(`<p class="lf-pop-name">${esc(band.label)} coverage</p><p class="lf-pop-meta">${esc(p.found)} found${p.estimate > 0 ? ` of ~${esc(p.estimate)} estimated` : ''}${by ? ` · ${esc(by)}` : ''}</p><p class="lf-pop-meta">${esc(band.hint)}</p>`)
            .addTo(map);
    });
    for (const layer of ['leads-dot', 'cells-fill']) {
        map.on('mouseenter', layer, () => (map.getCanvas().style.cursor = 'pointer'));
        map.on('mouseleave', layer, () => (map.getCanvas().style.cursor = ''));
    }
    resizer = new ResizeObserver(() => map.resize());
    resizer.observe(el.value);
    load();
});

watch(dark, (v) => map?.setStyle(STYLE(v)));
watch(() => props.refreshKey, load);
onBeforeUnmount(() => { resizer?.disconnect(); popup?.remove(); map?.remove(); });
</script>

<template>
    <section class="bezel" aria-labelledby="map-title">
        <div class="bezel-core overflow-hidden">
            <div class="flex flex-wrap items-start justify-between gap-3 p-5 sm:p-6">
                <div>
                    <h2 id="map-title" class="flex items-center gap-2 text-[15px] font-semibold tracking-tight"><PhMapTrifold :size="17" weight="light" class="text-surface-400" /> Map &amp; coverage</h2>
                    <p v-if="summary" class="mt-1 text-sm text-surface-500">
                        <template v-if="summary.band">Coverage looks <span class="font-medium text-surface-800 dark:text-surface-100">{{ BAND[summary.band].label.toLowerCase() }}</span> where sources overlap ({{ summary.measured_found }} found of ~{{ summary.measured_estimate }} estimated).</template>
                        <template v-else>Not enough overlap between sources to estimate coverage yet<span v-if="summary.sources_requested?.length"> (searched {{ summary.sources_requested.map((s) => SOURCE[s] ?? s).join(' + ') }})</span>.</template>
                    </p>
                    <p v-else-if="!loading" class="mt-1 text-sm text-surface-500">Coverage is measured when the search finishes.</p>
                </div>
                <ul class="flex flex-wrap gap-x-3 gap-y-1 text-xs text-surface-500" aria-label="Coverage legend">
                    <li v-for="b in ['high', 'medium', 'low', 'insufficient']" :key="b" class="flex items-center gap-1.5"><span class="h-2.5 w-2.5 rounded-sm" :style="{ background: BAND[b].color }" /> {{ BAND[b].label }}</li>
                </ul>
            </div>
            <div class="relative h-[22rem] border-t border-black/5 sm:h-[26rem] dark:border-white/5">
                <div ref="el" class="h-full w-full" role="region" aria-label="Map of leads and coverage cells" />
                <p v-if="error" class="absolute inset-x-4 top-4 rounded-xl bg-red-500/10 px-3 py-2 text-sm text-red-700 backdrop-blur dark:text-red-300" role="alert">{{ error }}</p>
                <div v-if="loading" class="absolute inset-0 animate-pulse bg-black/[0.03] dark:bg-white/[0.03]" aria-hidden="true" />
            </div>
        </div>
    </section>
</template>

<style scoped>
:deep(.maplibregl-popup-content) { border-radius: 12px; padding: 10px 12px; background: var(--p-content-background, #fff); color: inherit; box-shadow: 0 8px 30px rgb(0 0 0 / 0.25); }
:deep(.maplibregl-popup-tip) { display: none; }
:deep(.lf-pop-name) { font-weight: 600; font-size: 13px; line-height: 1.3; }
:deep(.lf-pop-meta) { margin-top: 2px; font-size: 12px; color: var(--p-surface-500); }
:deep(.lf-pop-btn) { margin-top: 8px; font-size: 12px; font-weight: 500; color: var(--p-primary-600, #d9622c); }
:deep(.maplibregl-ctrl-attrib) { font-size: 10px; }
</style>
