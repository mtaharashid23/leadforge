<script setup>
import { PhArrowLeft, PhArrowUpRight, PhGlobeHemisphereWest, PhGoogleLogo, PhMapPin, PhMapTrifold, PhPencilSimple, PhWarningCircle, PhX } from '@phosphor-icons/vue';
import { useToast } from 'primevue/usetoast';
import { computed, onMounted, reactive, ref, watch } from 'vue';
import { useRouter } from 'vue-router';
import { fieldErrors, http } from '../api/http';
import AreaPicker from '../components/AreaPicker.vue';
import CountrySelect from '../components/CountrySelect.vue';
import { useAuthStore } from '../stores/auth';

const router = useRouter();
const toast = useToast();

const auth = useAuthStore();
// Niche profiles (spec §6): what the user sells and who buys it. Picking one fills the keywords and also
// sends its synonyms, exclusions and need signals with the search.
const profiles = ref([]);
const profilesError = ref('');
onMounted(async () => {
    try {
        profiles.value = (await http.get('/profiles')).data.data;
    } catch {
        profilesError.value = 'Profiles could not be loaded; keywords still work.';
    }
});
const activeProfile = computed(() => profiles.value.find((x) => x.id === form.profile_id) ?? null);

const form = reactive({
    keywords: ['dentist', 'dental clinic'],
    profile_id: null,
    lat: 24.8607,
    lng: 67.0011,
    radius_km: 3,
    country: 'PK',
    place_label: 'Karachi, Sindh, Pakistan',
    sources: ['maps', 'osm'],
});
const draft = ref('');
// Repeat: a saved search re-runs on its own and lists only businesses never seen before as "new".
const REPEAT = [
    { id: '', label: 'Once' }, { id: 'daily', label: 'Every day' }, { id: 'weekly', label: 'Every week' }, { id: 'monthly', label: 'Every month' },
];
const repeat = ref('');
const errors = ref({});
const submitting = ref(false);

function addKeyword() {
    const parts = draft.value.split(',').map((s) => s.trim().toLowerCase()).filter((s) => s.length >= 2);
    for (const p of parts) if (!form.keywords.includes(p) && form.keywords.length < 5) form.keywords.push(p);
    draft.value = '';
}
function removeKeyword(k) {
    form.keywords = form.keywords.filter((x) => x !== k);
}
function applyProfile(p) {
    if (form.profile_id === p.id) {
        form.profile_id = null; // second click: back to plain keywords
        return;
    }
    form.profile_id = p.id;
    form.keywords = p.keywords.slice(0, 5);
}
watch(() => form.country, (c) => c === 'US' && (form.sources = form.sources.filter((x) => x !== 'commoncrawl')));
function toggleSource(s) {
    form.sources = form.sources.includes(s) ? form.sources.filter((x) => x !== s) : [...form.sources, s];
}
// A whole country or state as the centre means "search a few km around its middle" (for the US that is
// rural Kansas), which is never what was meant. Moving the centre on the map clears the warning.
const picked = ref(null);
function onPlace(r) {
    if (r.country) form.country = r.country;
    form.place_label = r.label;
    picked.value = { scope: r.scope ?? 'local', lat: +r.lat.toFixed(6), lng: +r.lng.toFixed(6), name: r.label.split(',')[0] };
}
const broadPlace = computed(() =>
    picked.value && picked.value.scope !== 'local' && picked.value.lat === form.lat && picked.value.lng === form.lng ? picked.value : null,
);

// Planning numbers, mirroring the worker: ~2 km starting cells (workers/leadforge/connectors/maps/grid.py),
// each Google query = keywords + up to 2 profile synonyms. Busy cells zoom in (up to 4 more page loads
// each), so the honest answer is a range. ~4.5 s per page load at the polite pace (measured).
const MAPS_SECONDS = 4.5;
const estimate = computed(() => {
    const radiusM = form.radius_km * 1000;
    const n = Math.max(1, Math.ceil((2 * radiusM) / 2000));
    const size = (2 * radiusM) / n;
    let cells = 0;
    for (let row = 0; row < n; row++) {
        for (let col = 0; col < n; col++) {
            const ny = Math.max(Math.abs(-radiusM + (row + 0.5) * size) - size / 2, 0);
            const nx = Math.max(Math.abs(-radiusM + (col + 0.5) * size) - size / 2, 0);
            if (Math.hypot(nx, ny) <= radiusM) cells++;
        }
    }
    const extra = Math.min(2, (activeProfile.value?.synonyms ?? []).filter((x) => !form.keywords.includes(x)).length);
    const queries = form.sources.includes('maps') ? form.keywords.length + extra : 0;
    const low = cells * queries;
    const high = low * 5;
    const mins = (k) => Math.max(1, Math.round((k * MAPS_SECONDS) / 60));
    return { low, high, minLow: mins(low), minHigh: mins(high), queries };
});

const clientError = computed(() => {
    if (!form.keywords.length) return 'Add at least one keyword.';
    if (!form.sources.length) return 'Pick at least one source.';
    if (!/^[A-Z]{2}$/.test(form.country ?? '')) return 'Choose a country.';
    if (broadPlace.value) return `“${broadPlace.value.name}” is a whole ${broadPlace.value.scope === 'country' ? 'country' : 'region'}. Pick a city or neighbourhood.`;
    return '';
});

async function submit() {
    if (draft.value.trim()) addKeyword();
    if (clientError.value) return;
    submitting.value = true;
    errors.value = {};
    try {
        const params = { ...form, country: form.country.toUpperCase() };
        let searchId;
        if (repeat.value) {
            const name = `${form.keywords.join(', ')}${form.place_label ? ' · ' + form.place_label.split(',')[0] : ''}`.slice(0, 120);
            const { data } = await http.post('/saved-searches', { name, frequency: repeat.value, params });
            searchId = data.data.first_search.id;
        } else {
            searchId = (await http.post('/searches', { type: 'leads', params })).data.data.id;
        }
        toast.add({ severity: 'success', summary: 'Search started', detail: 'Workers are looking for businesses now.', life: 3000 });
        router.push({ name: 'search', params: { id: searchId } });
    } catch (e) {
        errors.value = fieldErrors(e);
        if (!Object.keys(errors.value).length) {
            toast.add({ severity: 'error', summary: 'Search not started', detail: e.response?.data?.message ?? 'Server error. Try again.', life: 5000 });
        }
    } finally {
        submitting.value = false;
    }
}

const firstError = computed(() => Object.values(errors.value)[0] ?? '');
</script>

<template>
    <section class="space-y-8">
        <RouterLink :to="{ name: 'searches' }" class="ghost-btn -ml-3"><PhArrowLeft :size="16" weight="light" /> Overview</RouterLink>

        <div class="animate-rise">
            <span class="eyebrow">New search</span>
            <h1 class="mt-4 text-4xl font-semibold tracking-[-0.03em] sm:text-5xl">Who are you looking for?</h1>
            <p class="mt-2 max-w-xl text-[15px] text-surface-500">Pick a niche and draw the area. LeadForge searches Google Maps, OpenStreetMap and Foursquare, merges duplicates, then checks each website for contacts.</p>
        </div>

        <form class="grid gap-4 lg:grid-cols-12" novalidate @submit.prevent="submit">
            <!-- Niche -->
            <div class="bezel animate-rise lg:col-span-5 [animation-delay:80ms]">
                <div class="bezel-core h-full space-y-6 p-6">
                    <div>
                        <h2 class="text-[15px] font-semibold tracking-tight">Niche</h2>
                        <p class="mt-1 text-sm text-surface-500">Pick what you sell, or just type keywords (up to 5).</p>
                    </div>
                    <div class="space-y-2">
                        <div class="flex items-center justify-between gap-2">
                            <span class="text-[13px] font-medium">Profile</span>
                            <RouterLink v-if="auth.can('profiles.manage')" :to="{ name: 'profiles' }" class="ghost-btn !h-7 text-xs"><PhPencilSimple :size="13" weight="light" /> Manage</RouterLink>
                        </div>
                        <div class="flex flex-wrap gap-2" role="group" aria-label="Niche profiles">
                            <button v-for="p in profiles" :key="p.id" type="button" class="chip-toggle" :aria-pressed="form.profile_id === p.id" @click="applyProfile(p)">{{ p.name }}</button>
                            <span v-if="!profiles.length && !profilesError" class="h-8 w-48 animate-pulse rounded-full bg-black/5 dark:bg-white/5" aria-hidden="true" />
                        </div>
                        <p v-if="profilesError" class="text-xs text-amber-700 dark:text-amber-300">{{ profilesError }}</p>
                        <div v-if="activeProfile" class="space-y-1 rounded-xl bg-primary-500/[0.06] px-3 py-2.5 text-xs text-surface-600 dark:text-surface-300" aria-live="polite">
                            <p v-if="activeProfile.offer"><span class="text-surface-500">You sell:</span> {{ activeProfile.offer }}</p>
                            <p v-if="activeProfile.synonyms.length"><span class="text-surface-500">Also searches:</span> {{ activeProfile.synonyms.join(', ') }}</p>
                            <p v-if="activeProfile.exclusions.length"><span class="text-surface-500">Skips:</span> {{ activeProfile.exclusions.join(', ') }}</p>
                        </div>
                    </div>
                    <div class="space-y-2">
                        <label for="kw" class="text-[13px] font-medium">Keywords</label>
                        <div class="flex min-h-11 flex-wrap items-center gap-1.5 rounded-xl border border-black/10 px-2 py-1.5 focus-within:border-primary-500 dark:border-white/10 dark:bg-white/[0.03]">
                            <span v-for="k in form.keywords" :key="k" class="inline-flex items-center gap-1 rounded-lg bg-primary-500/12 py-1 pl-2.5 pr-1 text-[13px] text-primary-700 dark:text-primary-300">
                                {{ k }}
                                <button type="button" class="rounded p-0.5 hover:bg-primary-500/20" :aria-label="`Remove ${k}`" @click="removeKeyword(k)"><PhX :size="12" weight="bold" /></button>
                            </span>
                            <input
                                id="kw"
                                v-model="draft"
                                class="min-w-[8rem] flex-1 bg-transparent px-1.5 py-1 text-sm outline-none placeholder:text-surface-400"
                                :placeholder="form.keywords.length >= 5 ? 'Max 5 keywords' : 'Type and press Enter'"
                                :disabled="form.keywords.length >= 5"
                                @keydown="(e) => (e.key === 'Enter' || e.key === ',') && (e.preventDefault(), addKeyword())"
                                @blur="draft.trim() && addKeyword()"
                            />
                        </div>
                        <p class="text-xs text-surface-500">Each keyword is a separate Google Maps search, so more keywords find more businesses but take longer.</p>
                    </div>

                    <div class="space-y-2">
                        <span class="text-[13px] font-medium">Sources</span>
                        <div class="flex flex-wrap gap-2" role="group" aria-label="Sources">
                            <button type="button" class="chip-toggle" :aria-pressed="form.sources.includes('maps')" @click="toggleSource('maps')"><PhGoogleLogo :size="15" weight="light" /> Google Maps</button>
                            <button type="button" class="chip-toggle" :aria-pressed="form.sources.includes('osm')" @click="toggleSource('osm')"><PhMapTrifold :size="15" weight="light" /> OpenStreetMap</button>
                            <button type="button" class="chip-toggle" :aria-pressed="form.sources.includes('fsq')" title="Foursquare open places, used when its country data has been downloaded" @click="toggleSource('fsq')"><PhMapPin :size="15" weight="light" /> Foursquare</button>
                            <button
                                type="button"
                                class="chip-toggle disabled:cursor-not-allowed disabled:opacity-50"
                                :aria-pressed="form.sources.includes('commoncrawl')"
                                :disabled="form.country === 'US'"
                                :title="form.country === 'US' ? 'Common Crawl finds sites on country domains (.pk, .ae, .co.uk…); US businesses use .com, too large to search this way' : 'Business websites from the public Common Crawl index, checked by our own crawl. Slower: adds a few minutes.'"
                                @click="toggleSource('commoncrawl')"
                            ><PhGlobeHemisphereWest :size="15" weight="light" /> Common Crawl</button>
                        </div>
                    </div>

                    <div class="space-y-2">
                        <span id="repeat-label" class="text-[13px] font-medium">Repeat</span>
                        <div class="flex flex-wrap gap-2" role="radiogroup" aria-labelledby="repeat-label">
                            <button v-for="r in REPEAT" :key="r.id" type="button" role="radio" class="chip-toggle" :aria-checked="repeat === r.id" :aria-pressed="repeat === r.id" @click="repeat = r.id">{{ r.label }}</button>
                        </div>
                        <p class="text-xs text-surface-500">Repeating searches run on their own and mark businesses you have never seen as <em>new</em>.</p>
                    </div>

                    <div class="space-y-2">
                        <label for="country" class="text-[13px] font-medium">Country</label>
                        <CountrySelect v-model="form.country" input-id="country" :invalid="!!errors['params.country']" aria-describedby="country-help" />
                        <p id="country-help" class="text-xs text-surface-500">Sets phone formats and Google's region, and focuses place search. Picked automatically when you choose a place.</p>
                    </div>
                </div>
            </div>

            <!-- Area -->
            <div class="bezel animate-rise lg:col-span-7 [animation-delay:140ms]">
                <div class="bezel-core h-full space-y-5 p-6">
                    <div>
                        <h2 class="text-[15px] font-semibold tracking-tight">Area</h2>
                        <p class="mt-1 truncate text-sm text-surface-500" :title="form.place_label">{{ form.place_label || 'Pick a place or click the map' }}</p>
                    </div>
                    <div v-if="broadPlace" class="mb-4 flex items-start gap-2.5 rounded-2xl bg-amber-500/10 px-4 py-3 text-sm text-amber-800 dark:text-amber-200" role="alert">
                        <PhWarningCircle :size="18" weight="light" class="mt-px shrink-0" />
                        <p>
                            <span class="font-medium">“{{ broadPlace.name }}” is a whole {{ broadPlace.scope === 'country' ? 'country' : 'region' }}.</span>
                            LeadForge searches a {{ form.radius_km }} km circle around its middle, which is usually empty countryside.
                            Search for a city or neighbourhood, or click the map where you want to look.
                        </p>
                    </div>
                    <AreaPicker v-model:lat="form.lat" v-model:lng="form.lng" v-model:radius-km="form.radius_km" :country="form.country" @place="onPlace" />
                </div>
            </div>

            <!-- Submit bar -->
            <div class="bezel animate-rise lg:col-span-12 [animation-delay:200ms]">
                <div class="bezel-core flex flex-col gap-4 p-5 sm:flex-row sm:items-center sm:justify-between">
                    <div class="text-sm">
                        <p v-if="clientError || firstError" class="flex items-center gap-2 text-red-600 dark:text-red-400" role="alert"><PhWarningCircle :size="17" weight="light" /> {{ clientError || firstError }}</p>
                        <p v-else-if="!estimate.queries" class="text-surface-500">OpenStreetMap and Foursquare only · usually under a minute.</p>
                        <p v-else class="text-surface-500">
                            <span class="tabular font-mono text-surface-800 dark:text-surface-100">{{ estimate.low }}–{{ estimate.high }}</span> Google Maps page loads ·
                            <span class="tabular font-mono text-surface-800 dark:text-surface-100">~{{ estimate.minLow === estimate.minHigh ? estimate.minLow : `${estimate.minLow}–${estimate.minHigh}` }} min</span> at a polite pace.
                            <span class="block text-xs">Busy areas zoom in for more results, so the higher number is likelier in a city centre.</span>
                        </p>
                    </div>
                    <button type="submit" class="pill-btn justify-between sm:min-w-[12rem]" :disabled="submitting || !!clientError">
                        {{ submitting ? 'Starting…' : 'Find businesses' }}
                        <span class="pill-btn-icon"><PhArrowUpRight :size="16" weight="bold" /></span>
                    </button>
                </div>
            </div>
        </form>
    </section>
</template>
