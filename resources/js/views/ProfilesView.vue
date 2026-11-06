<script setup>
import { PhArrowLeft, PhPencilSimple, PhPlus, PhSparkle, PhTarget, PhTrash } from '@phosphor-icons/vue';
import Dialog from 'primevue/dialog';
import { useToast } from 'primevue/usetoast';
import { computed, onBeforeUnmount, reactive, ref, nextTick } from 'vue';
import { fieldErrors, http } from '../api/http';
import ChipInput from '../components/ChipInput.vue';
import { useAuthStore } from '../stores/auth';

/** Niche profiles (spec §6): what you sell, who buys it, and what makes a business need it. */
const auth = useAuthStore();
const toast = useToast();
const canEdit = computed(() => auth.can('profiles.manage'));

const SIGNALS = [
    { id: 'no_website', label: 'No website', hint: 'Business has no website at all' },
    { id: 'site_issues', label: 'Website problems', hint: 'Slow, not mobile-friendly, no HTTPS, outdated' },
    { id: 'no_analytics', label: 'No analytics / ad pixel', hint: 'Not measuring visitors or running ads' },
    { id: 'no_booking', label: 'No online booking', hint: 'No booking widget on the site' },
    { id: 'low_rating', label: 'Low rating', hint: 'Google rating under 4.0' },
    { id: 'no_social', label: 'No social profiles', hint: 'No Facebook / Instagram / LinkedIn found' },
];
const SIGNAL_LABEL = Object.fromEntries(SIGNALS.map((s) => [s.id, s.label]));

const profiles = ref([]);
const loading = ref(true);
const error = ref('');
async function load() {
    loading.value = true;
    try {
        profiles.value = (await http.get('/profiles')).data.data;
        error.value = '';
    } catch {
        error.value = 'Could not load profiles. Refresh to try again.';
    } finally {
        loading.value = false;
    }
}
load();

// Free AI status (spec §27): off means suggestions come from the built-in multilingual word lists only.
const ai = ref(null);
http.get('/ai/status').then(({ data }) => (ai.value = data.data)).catch(() => {});
const aiLabel = computed(() => {
    if (!ai.value) return '';
    if (!ai.value.active) return 'AI off: suggestions come from built-in word lists (free)';
    return `AI on: ${ai.value.providers.filter((p) => p.configured).map((p) => p.label).join(', ')}`;
});

// Keyword suggestions run in the worker; poll the profile until they arrive.
const suggesting = ref(false);
const suggestions = ref(null);
let pollTimer = null;
onBeforeUnmount(() => clearTimeout(pollTimer));
async function suggest() {
    if (!form.id) return;
    suggesting.value = true;
    suggestions.value = null;
    try {
        await http.post(`/profiles/${form.id}/suggest`);
        const started = Date.now();
        const poll = async () => {
            const { data } = await http.get(`/profiles/${form.id}`);
            if (data.data.suggestions) {
                suggestions.value = data.data.suggestions;
                suggesting.value = false;
            } else if (Date.now() - started < 60000 && editing.value === form.id) {
                pollTimer = setTimeout(poll, 1500);
            } else {
                suggesting.value = false;
                toast.add({ severity: 'info', summary: 'Still working', detail: 'Suggestions are taking long; try again in a minute.', life: 4000 });
            }
        };
        poll();
    } catch {
        suggesting.value = false;
        toast.add({ severity: 'error', summary: 'Could not suggest terms', detail: 'Try again.', life: 4000 });
    }
}
const pending = computed(() => {
    const have = new Set([...form.keywords, ...form.synonyms]);
    const list = (k) => (suggestions.value?.[k] ?? []).filter((x) => !have.has(x));
    return { rules: list('rules'), ai: list('ai') };
});
function addSuggestion(x) {
    if (!form.synonyms.includes(x) && form.synonyms.length < 20) form.synonyms = [...form.synonyms, x];
}

const empty = () => ({ id: null, name: '', offer: '', ideal_customer: '', keywords: [], synonyms: [], exclusions: [], need_signals: [] });
const editing = ref(null);
const form = reactive(empty());
const errors = ref({});
const saving = ref(false);
const confirmDelete = ref(null);

function open(p = null) {
    Object.assign(form, empty(), p ? JSON.parse(JSON.stringify(p)) : {});
    errors.value = {};
    suggestions.value = null;
    suggesting.value = false;
    editing.value = p ? p.id : 'new';
}
function toggleSignal(id) {
    form.need_signals = form.need_signals.includes(id) ? form.need_signals.filter((x) => x !== id) : [...form.need_signals, id];
}
async function save() {
    saving.value = true;
    errors.value = {};
    const body = { name: form.name, offer: form.offer || null, ideal_customer: form.ideal_customer || null, keywords: form.keywords,
        synonyms: form.synonyms, exclusions: form.exclusions, need_signals: form.need_signals };
    try {
        if (form.id) await http.put(`/profiles/${form.id}`, body);
        else await http.post('/profiles', body);
        toast.add({ severity: 'success', summary: form.id ? 'Profile updated' : 'Profile created', detail: 'New searches use it from now on.', life: 2500 });
        editing.value = null;
        load();
    } catch (e) {
        errors.value = fieldErrors(e);
        await nextTick();
        document.querySelector('.p-dialog [aria-invalid="true"]')?.focus();
        if (!Object.keys(errors.value).length) toast.add({ severity: 'error', summary: 'Not saved', detail: 'Try again.', life: 4000 });
    } finally {
        saving.value = false;
    }
}
async function remove(p) {
    try {
        await http.delete(`/profiles/${p.id}`);
        profiles.value = profiles.value.filter((x) => x.id !== p.id);
        toast.add({ severity: 'success', summary: 'Profile deleted', detail: 'Past searches keep their copy.', life: 2500 });
    } catch {
        toast.add({ severity: 'error', summary: 'Not deleted', detail: 'Try again.', life: 4000 });
    } finally {
        confirmDelete.value = null;
    }
}
const err = (k) => errors.value[k] ?? Object.entries(errors.value).find(([key]) => key.startsWith(`${k}.`))?.[1];
</script>

<template>
    <section class="space-y-8">
        <RouterLink :to="{ name: 'searches' }" class="ghost-btn -ml-3"><PhArrowLeft :size="16" weight="light" /> Overview</RouterLink>

        <div class="flex flex-wrap items-end justify-between gap-4">
            <div>
                <h1 class="flex items-center gap-2 text-3xl font-semibold tracking-tight"><PhTarget :size="28" weight="light" class="text-surface-400" /> Niche profiles</h1>
                <p class="mt-2 max-w-xl text-sm text-surface-500">What you sell and who buys it. A profile adds search terms, skips businesses you never want, and decides what counts as a <em>need</em> in the lead score.</p>
                <p v-if="aiLabel" class="mt-2 inline-flex items-center gap-1.5 rounded-full bg-black/[0.04] px-2.5 py-1 text-xs text-surface-600 dark:bg-white/[0.06] dark:text-surface-300"><PhSparkle :size="13" weight="light" /> {{ aiLabel }}</p>
            </div>
            <button v-if="canEdit" type="button" class="pill-btn" @click="open()"><PhPlus :size="16" weight="light" /> New profile</button>
        </div>

        <p v-if="error" class="rounded-xl bg-red-500/10 px-3 py-2.5 text-sm text-red-700 dark:text-red-300" role="alert">{{ error }}</p>

        <div v-if="loading" class="grid gap-4 md:grid-cols-2 xl:grid-cols-3" aria-busy="true">
            <div v-for="i in 6" :key="i" class="h-48 animate-pulse rounded-3xl bg-black/5 dark:bg-white/5" />
        </div>

        <ul v-else class="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            <li v-for="p in profiles" :key="p.id" class="bezel">
                <div class="bezel-core flex h-full flex-col gap-3 p-5">
                    <div class="flex items-start justify-between gap-3">
                        <div class="min-w-0">
                            <p class="flex items-center gap-1.5 text-xs text-surface-500"><PhTarget :size="13" weight="light" /> {{ p.is_preset ? 'Starter profile' : 'Your profile' }} · v{{ p.version }}</p>
                            <h2 class="mt-1 font-semibold leading-snug">{{ p.name }}</h2>
                        </div>
                        <div v-if="canEdit" class="flex shrink-0 gap-1">
                            <button type="button" class="ghost-btn h-8 w-8 justify-center px-0" :aria-label="`Edit ${p.name}`" @click="open(p)"><PhPencilSimple :size="15" weight="light" /></button>
                            <button type="button" class="ghost-btn h-8 w-8 justify-center px-0 hover:!text-red-600" :aria-label="`Delete ${p.name}`" @click="confirmDelete = p"><PhTrash :size="15" weight="light" /></button>
                        </div>
                    </div>
                    <p v-if="p.offer" class="text-sm"><span class="text-surface-500">Sells:</span> {{ p.offer }}</p>
                    <p class="text-[13px] text-surface-600 dark:text-surface-300"><span class="text-surface-500">Searches:</span> {{ [...p.keywords, ...p.synonyms].join(', ') }}</p>
                    <div class="mt-auto flex flex-wrap gap-1.5 pt-1">
                        <span v-for="s in p.need_signals" :key="s" class="rounded-full bg-amber-500/12 px-2.5 py-1 text-xs text-amber-800 dark:text-amber-300">{{ SIGNAL_LABEL[s] ?? s }}</span>
                        <span v-if="!p.need_signals.length" class="text-xs text-surface-500">Scored on fit, reach and size only</span>
                    </div>
                    <div v-if="confirmDelete?.id === p.id" class="rounded-2xl bg-red-500/[0.07] p-3 text-sm" role="alertdialog" :aria-labelledby="`del-${p.id}`">
                        <p :id="`del-${p.id}`" class="font-medium">Delete “{{ p.name }}”?</p>
                        <p class="mt-1 text-xs text-surface-500">Past searches keep their own copy of it.</p>
                        <div class="mt-2 flex justify-end gap-2">
                            <button type="button" class="ghost-btn !h-8" @click="confirmDelete = null">Cancel</button>
                            <button type="button" class="inline-flex h-8 items-center rounded-full bg-red-600 px-3 text-sm font-medium text-white hover:bg-red-700" @click="remove(p)">Delete</button>
                        </div>
                    </div>
                </div>
            </li>
        </ul>

        <Dialog :visible="editing !== null" modal :draggable="false" :header="form.id ? 'Edit profile' : 'New profile'" class="w-[min(40rem,calc(100vw-2rem))]" @update:visible="(v) => !v && (editing = null)">
            <form id="profile-form" class="space-y-5" novalidate @submit.prevent="save">
                <div class="space-y-1.5">
                    <label for="pf-name" class="text-[13px] font-medium">Name</label>
                    <input id="pf-name" v-model="form.name" autofocus class="lf-input w-full" maxlength="120" :aria-invalid="!!err('name') || undefined" aria-describedby="pf-name-err" />
                    <p v-if="err('name')" id="pf-name-err" class="text-xs text-red-600 dark:text-red-400">{{ err('name') }}</p>
                </div>
                <div class="space-y-1.5">
                    <label for="pf-offer" class="text-[13px] font-medium">What you sell</label>
                    <input id="pf-offer" v-model="form.offer" class="lf-input w-full" maxlength="200" placeholder="e.g. Embroidery digitizing and patches" />
                </div>
                <div class="space-y-1.5">
                    <label for="pf-ideal" class="text-[13px] font-medium">Ideal customer</label>
                    <textarea id="pf-ideal" v-model="form.ideal_customer" rows="2" class="lf-input w-full !h-auto py-2" maxlength="2000" placeholder="Who buys it and why" />
                </div>
                <div class="space-y-1.5">
                    <label for="pf-kw" class="text-[13px] font-medium">Keywords <span class="font-normal text-surface-500">(up to 5, searched on every source)</span></label>
                    <ChipInput id="pf-kw" v-model="form.keywords" :max="5" :invalid="!!err('keywords')" describedby="pf-kw-err" />
                    <p v-if="err('keywords')" id="pf-kw-err" class="text-xs text-red-600 dark:text-red-400">{{ err('keywords') }}</p>
                </div>
                <div class="space-y-1.5">
                    <div class="flex flex-wrap items-center justify-between gap-2">
                        <label for="pf-syn" class="text-[13px] font-medium">Synonyms <span class="font-normal text-surface-500">(OSM + Foursquare use all; Google Maps the first 2)</span></label>
                        <button v-if="form.id" type="button" class="ghost-btn !h-8 text-xs" :disabled="suggesting" @click="suggest">
                            <PhSparkle :size="14" weight="light" /> {{ suggesting ? 'Finding terms…' : 'Suggest terms' }}
                        </button>
                    </div>
                    <ChipInput id="pf-syn" v-model="form.synonyms" :max="20" />
                    <div v-if="suggestions" class="space-y-2 rounded-xl bg-black/[0.03] p-3 dark:bg-white/[0.04]" aria-live="polite">
                        <p v-if="!pending.rules.length && !pending.ai.length" class="text-xs text-surface-500">No new terms found for these keywords.</p>
                        <div v-for="group in [['rules', 'From word lists (many languages)'], ['ai', 'From AI']]" v-show="pending[group[0]].length" :key="group[0]" class="space-y-1.5">
                            <p class="text-[11px] uppercase tracking-[0.1em] text-surface-500">{{ group[1] }}</p>
                            <div class="flex flex-wrap gap-1.5">
                                <button v-for="x in pending[group[0]]" :key="x" type="button" class="chip-toggle !h-7 !text-xs" :aria-label="`Add ${x} to synonyms`" @click="addSuggestion(x)"><PhPlus :size="12" weight="light" /> {{ x }}</button>
                            </div>
                        </div>
                        <p v-if="suggestions.ai_status === 'failed'" class="text-xs text-amber-700 dark:text-amber-300">AI did not answer this time; word-list suggestions still work.</p>
                    </div>
                </div>
                <div class="space-y-1.5">
                    <label for="pf-exc" class="text-[13px] font-medium">Never include <span class="font-normal text-surface-500">(businesses whose name or category has these)</span></label>
                    <ChipInput id="pf-exc" v-model="form.exclusions" :max="20" placeholder="e.g. sewing machine" />
                </div>
                <fieldset class="space-y-2">
                    <legend class="text-[13px] font-medium">A business needs your offer when it has…</legend>
                    <div class="flex flex-wrap gap-2">
                        <button v-for="s in SIGNALS" :key="s.id" type="button" class="chip-toggle" :aria-pressed="form.need_signals.includes(s.id)" :title="s.hint" @click="toggleSignal(s.id)">{{ s.label }}</button>
                    </div>
                    <p class="text-xs text-surface-500">None selected: the score ignores “need” and uses fit, reach and size.</p>
                </fieldset>
            </form>
            <template #footer>
                <button type="button" class="ghost-btn !h-10 px-4" @click="editing = null">Cancel</button>
                <button type="submit" form="profile-form" class="pill-btn" :disabled="saving">{{ saving ? 'Saving…' : 'Save profile' }}</button>
            </template>
        </Dialog>
    </section>
</template>
