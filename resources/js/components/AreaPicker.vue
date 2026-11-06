<script setup>
import { PhCrosshair, PhMagnifyingGlass, PhMapPin, PhX } from '@phosphor-icons/vue';
import Slider from 'primevue/slider';
import { onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { http } from '../api/http';
import GodsEyeMap from './GodsEyeMap.vue';

/** Area picker: place search (biased to the chosen country), god's-eye map, radius slider. */
const props = defineProps({
    lat: { type: Number, required: true },
    lng: { type: Number, required: true },
    radiusKm: { type: Number, required: true },
    country: { type: String, default: '' },
});
const emit = defineEmits(['update:lat', 'update:lng', 'update:radiusKm', 'place']);

const query = ref('');
const results = ref([]);
const searching = ref(false);
const searchError = ref('');
const open = ref(false);
const active = ref(-1);
const boxEl = ref(null);
let timer, lastQuery;

function setCentre({ lat, lng }) {
    emit('update:lat', lat);
    emit('update:lng', lng);
}

watch(query, (q) => {
    clearTimeout(timer);
    searchError.value = '';
    if (q.trim().length < 3) {
        results.value = [];
        open.value = false;
        return;
    }
    timer = setTimeout(() => geocode(q.trim()), 450);
});

async function geocode(q) {
    lastQuery = q;
    searching.value = true;
    try {
        const { data } = await http.get('/geocode', { params: { q, lat: props.lat, lng: props.lng, ...(props.country ? { country: props.country } : {}) } });
        if (lastQuery !== q) return;
        results.value = data.data;
        active.value = data.data.length ? 0 : -1;
        open.value = true;
        if (!data.data.length) searchError.value = 'No places found. Try a city or neighbourhood name.';
    } catch {
        if (lastQuery === q) searchError.value = 'Place search is unavailable right now. Click the map to set the centre instead.';
    } finally {
        if (lastQuery === q) searching.value = false;
    }
}

function clearQuery() {
    query.value = '';
    results.value = [];
    open.value = false;
    searchError.value = '';
}

function onKey(e) {
    if (e.key === 'Escape') return (open.value = false);
    if (!open.value || !results.value.length) return;
    if (e.key === 'ArrowDown') {
        e.preventDefault();
        active.value = (active.value + 1) % results.value.length;
    } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        active.value = (active.value - 1 + results.value.length) % results.value.length;
    } else if (e.key === 'Enter' && active.value >= 0) {
        e.preventDefault();
        pick(results.value[active.value]);
    }
}

function onOutside(e) {
    if (boxEl.value && !boxEl.value.contains(e.target)) open.value = false;
}
onMounted(() => document.addEventListener('pointerdown', onOutside));
onBeforeUnmount(() => document.removeEventListener('pointerdown', onOutside));

function pick(r) {
    emit('update:lat', +r.lat.toFixed(6));
    emit('update:lng', +r.lng.toFixed(6));
    emit('place', r);
    query.value = '';
    results.value = [];
    open.value = false;
}

function locateMe() {
    if (!navigator.geolocation) {
        searchError.value = 'This browser cannot share your location.';
        return;
    }
    navigator.geolocation.getCurrentPosition(
        (pos) => {
            setCentre({ lat: +pos.coords.latitude.toFixed(6), lng: +pos.coords.longitude.toFixed(6) });
        },
        () => (searchError.value = 'Location permission was denied. Search a place or click the map instead.'),
    );
}
</script>

<template>
    <div class="space-y-4">
        <div ref="boxEl" class="relative">
            <PhMagnifyingGlass :size="17" weight="light" class="pointer-events-none absolute left-3.5 top-[22px] z-10 -translate-y-1/2 text-surface-400" />
            <input
                v-model="query"
                type="text"
                inputmode="search"
                enterkeyhint="search"
                class="lf-input w-full !pl-10 !pr-20"
                placeholder="Search a city or area"
                aria-label="Search a place"
                autocomplete="off"
                role="combobox"
                aria-autocomplete="list"
                :aria-expanded="open && results.length > 0"
                aria-controls="place-results"
                :aria-activedescendant="open && active >= 0 ? `place-opt-${active}` : undefined"
                @keydown="onKey"
                @focus="results.length && (open = true)"
            />
            <div class="absolute right-1.5 top-[22px] flex -translate-y-1/2 items-center">
                <button v-if="query" type="button" class="flex h-8 w-8 items-center justify-center rounded-full text-surface-400 hover:bg-black/5 hover:text-surface-700 dark:hover:bg-white/5 dark:hover:text-surface-200" aria-label="Clear search" @click="clearQuery">
                    <PhX :size="15" weight="bold" />
                </button>
                <button type="button" class="flex h-8 w-8 items-center justify-center rounded-full text-surface-400 hover:bg-black/5 hover:text-primary-500 dark:hover:bg-white/5" aria-label="Use my location" title="Use my location" @click="locateMe">
                    <PhCrosshair :size="17" weight="light" />
                </button>
            </div>
            <ul
                v-if="open && results.length"
                id="place-results"
                role="listbox"
                class="absolute inset-x-0 top-full z-30 mt-2 max-h-72 overflow-y-auto rounded-2xl bg-white py-1.5 shadow-[0_0_0_1px_rgb(0_0_0/0.06),0_18px_40px_-14px_rgb(0_0_0/0.35)] dark:bg-[#17171b] dark:shadow-[0_0_0_1px_rgb(255_255_255/0.08),0_18px_40px_-14px_rgb(0_0_0/0.8)]"
            >
                <li v-for="(r, i) in results" :id="`place-opt-${i}`" :key="r.label + r.lat" role="option" :aria-selected="i === active">
                    <button
                        type="button"
                        tabindex="-1"
                        class="flex w-full items-start gap-2.5 px-4 py-2.5 text-left text-sm transition-colors"
                        :class="i === active ? 'bg-primary-500/10 text-primary-800 dark:text-primary-200' : 'hover:bg-black/[0.03] dark:hover:bg-white/[0.04]'"
                        @mouseenter="active = i"
                        @click="pick(r)"
                    >
                        <PhMapPin :size="16" weight="light" class="mt-0.5 shrink-0 text-primary-500" />
                        <span class="line-clamp-2">{{ r.label }}</span>
                    </button>
                </li>
            </ul>
            <p v-if="searching" class="mt-1.5 text-xs text-surface-500" aria-live="polite">Searching…</p>
            <p v-else-if="searchError" class="mt-1.5 text-xs text-amber-600 dark:text-amber-400" aria-live="polite">{{ searchError }}</p>
        </div>

        <GodsEyeMap :lat="lat" :lng="lng" :radius-km="radiusKm" @pick="setCentre" />

        <div class="space-y-2">
            <div class="flex items-center justify-between text-[13px]">
                <label id="radius-label" class="font-medium">Radius</label>
                <span class="tabular font-mono text-surface-600 dark:text-surface-300">{{ radiusKm.toFixed(1) }} km</span>
            </div>
            <Slider :model-value="radiusKm" :min="0.5" :max="25" :step="0.5" aria-labelledby="radius-label" @update:model-value="(v) => emit('update:radiusKm', v)" />
            <p class="tabular font-mono text-xs text-surface-500">Centre {{ lat.toFixed(4) }}, {{ lng.toFixed(4) }} · click the map to move it</p>
        </div>
    </div>
</template>
