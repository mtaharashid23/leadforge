<script setup>
import { PhArrowLeft, PhArrowUpRight, PhGoogleLogo, PhMapPin, PhMapTrifold, PhWarningCircle, PhX } from '@phosphor-icons/vue';
import { useToast } from 'primevue/usetoast';
import { computed, reactive, ref } from 'vue';
import { useRouter } from 'vue-router';
import { fieldErrors, http } from '../api/http';
import AreaPicker from '../components/AreaPicker.vue';
import CountrySelect from '../components/CountrySelect.vue';

const router = useRouter();
const toast = useToast();

const PRESETS = [
    { id: 'dentist', label: 'Dentists', keywords: ['dentist', 'dental clinic'] },
    { id: 'restaurant', label: 'Restaurants', keywords: ['restaurant'] },
    { id: 'salon', label: 'Salons', keywords: ['beauty salon', 'hair salon'] },
    { id: 'clinic', label: 'Clinics', keywords: ['clinic', 'doctor'] },
    { id: 'real estate', label: 'Real estate', keywords: ['real estate agency'] },
    { id: 'gym', label: 'Gyms', keywords: ['gym', 'fitness center'] },
    { id: 'embroidery', label: 'Embroidery & print', keywords: ['embroidery shop', 'screen printing'] },
    { id: 'lawyer', label: 'Law firms', keywords: ['lawyer', 'law firm'] },
];

const form = reactive({
    keywords: ['dentist', 'dental clinic'],
    preset: 'dentist',
    lat: 24.8607,
    lng: 67.0011,
    radius_km: 3,
    country: 'PK',
    place_label: 'Karachi, Sindh, Pakistan',
    sources: ['maps', 'osm'],
});
const draft = ref('');
const errors = ref({});
const submitting = ref(false);

function addKeyword() {
    const parts = draft.value.split(',').map((s) => s.trim().toLowerCase()).filter((s) => s.length >= 2);
    for (const p of parts) if (!form.keywords.includes(p) && form.keywords.length < 5) form.keywords.push(p);
    draft.value = '';
    form.preset = null;
}
function removeKeyword(k) {
    form.keywords = form.keywords.filter((x) => x !== k);
    form.preset = null;
}
function applyPreset(p) {
    form.keywords = [...p.keywords];
    form.preset = p.id;
}
function toggleSource(s) {
    form.sources = form.sources.includes(s) ? form.sources.filter((x) => x !== s) : [...form.sources, s];
}
function onPlace(r) {
    if (r.country) form.country = r.country;
    form.place_label = r.label;
}

// Rough planning numbers: ~2 km starting cells; dense areas split further, so this is a floor.
const estimate = computed(() => {
    const cells = Math.max(1, Math.round((Math.PI * form.radius_km ** 2) / 4));
    const searches = form.sources.includes('maps') ? cells * form.keywords.length : 0;
    const minutes = Math.max(1, Math.round((searches * 3.5) / 60));
    return { searches, minutes };
});

const clientError = computed(() => {
    if (!form.keywords.length) return 'Add at least one keyword.';
    if (!form.sources.length) return 'Pick at least one source.';
    if (!/^[A-Z]{2}$/.test(form.country ?? '')) return 'Choose a country.';
    return '';
});

async function submit() {
    if (draft.value.trim()) addKeyword();
    if (clientError.value) return;
    submitting.value = true;
    errors.value = {};
    try {
        const { data } = await http.post('/searches', { type: 'leads', params: { ...form, country: form.country.toUpperCase() } });
        toast.add({ severity: 'success', summary: 'Search started', detail: 'Workers are looking for businesses now.', life: 3000 });
        router.push({ name: 'search', params: { id: data.data.id } });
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
            <p class="mt-2 max-w-xl text-[15px] text-surface-500">Pick a niche and draw the area. LeadForge searches Google Maps and OpenStreetMap, merges duplicates, then checks each website for contacts.</p>
        </div>

        <form class="grid gap-4 lg:grid-cols-12" novalidate @submit.prevent="submit">
            <!-- Niche -->
            <div class="bezel animate-rise lg:col-span-5 [animation-delay:80ms]">
                <div class="bezel-core h-full space-y-6 p-6">
                    <div>
                        <h2 class="text-[15px] font-semibold tracking-tight">Niche</h2>
                        <p class="mt-1 text-sm text-surface-500">Start from a preset or type your own keywords (up to 5).</p>
                    </div>
                    <div class="flex flex-wrap gap-2" role="group" aria-label="Presets">
                        <button v-for="p in PRESETS" :key="p.id" type="button" class="chip-toggle" :aria-pressed="form.preset === p.id" @click="applyPreset(p)">{{ p.label }}</button>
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
                        </div>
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
                    <AreaPicker v-model:lat="form.lat" v-model:lng="form.lng" v-model:radius-km="form.radius_km" :country="form.country" @place="onPlace" />
                </div>
            </div>

            <!-- Submit bar -->
            <div class="bezel animate-rise lg:col-span-12 [animation-delay:200ms]">
                <div class="bezel-core flex flex-col gap-4 p-5 sm:flex-row sm:items-center sm:justify-between">
                    <div class="text-sm">
                        <p v-if="clientError || firstError" class="flex items-center gap-2 text-red-600 dark:text-red-400" role="alert"><PhWarningCircle :size="17" weight="light" /> {{ clientError || firstError }}</p>
                        <p v-else class="text-surface-500">
                            About <span class="tabular font-mono text-surface-800 dark:text-surface-100">{{ estimate.searches }}</span> map searches ·
                            <span class="tabular font-mono text-surface-800 dark:text-surface-100">~{{ estimate.minutes }} min</span> at a polite pace. Dense areas take longer.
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
