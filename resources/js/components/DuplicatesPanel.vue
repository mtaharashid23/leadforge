<script setup>
import { PhArrowCounterClockwise, PhCheck, PhCopySimple, PhGitMerge, PhMapPin, PhPhone, PhGlobe, PhX } from '@phosphor-icons/vue';
import { useToast } from 'primevue/usetoast';
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { http } from '../api/http';
import { useAuthStore } from '../stores/auth';

/**
 * Review queue for possible duplicates (spec §9 step 4): pairs the matcher was not sure enough to merge
 * on its own, side by side, plus recent merges with Undo. Merge/undo run in the worker; we poll until done.
 */
const props = defineProps({
    searchId: { type: Number, required: true },
    refreshKey: { type: [Number, String], default: 0 },
});
const emit = defineEmits(['changed']);

const auth = useAuthStore();
const toast = useToast();
const pairs = ref([]);
const merges = ref([]);
const loading = ref(true);
const error = ref('');
const busy = ref({}); // id -> 'merge' | 'reject' | 'undo'
const showAll = ref(false);

const SOURCE = { google_maps: 'Google Maps', osm: 'OpenStreetMap', fsq: 'Foursquare', commoncrawl: 'Common Crawl' };
const CONFLICT = {
    google_maps: 'Two separate Google listings',
    osm: 'Two separate OpenStreetMap entries',
    fsq: 'Two separate Foursquare places',
    contacts: 'Different phone and website',
};
const visibleMerges = computed(() => (showAll.value ? merges.value : merges.value.slice(0, 5)));
const pending = computed(() => pairs.value.filter((p) => p.status === 'pending'));
const working = computed(() => pairs.value.some((p) => p.status === 'merging') || merges.value.some((m) => m.undoing));

let seq = 0;
async function load({ silent = false } = {}) {
    const mine = ++seq;
    if (!silent) loading.value = true;
    try {
        const { data } = await http.get(`/searches/${props.searchId}/duplicates`);
        if (mine !== seq) return;
        const wasWorking = working.value;
        pairs.value = data.data;
        merges.value = data.meta.merges;
        error.value = '';
        if (wasWorking && !working.value) emit('changed');
    } catch {
        if (mine === seq) error.value = 'Could not load possible duplicates.';
    } finally {
        if (mine === seq) loading.value = false;
    }
}

let timer = null;
watch(working, (on) => {
    clearInterval(timer);
    timer = on ? setInterval(() => load({ silent: true }), 2000) : null;
});
onBeforeUnmount(() => clearInterval(timer));
watch(() => props.refreshKey, () => load({ silent: true }));
load();

const key = (kind, item) => (kind === 'undo' ? `m${item.id}` : `p${item.id}`);

async function act(kind, item) {
    const k = key(kind, item);
    busy.value = { ...busy.value, [k]: kind };
    try {
        if (kind === 'merge') {
            await http.post(`/duplicates/${item.id}/merge`);
            item.status = 'merging';
        } else if (kind === 'reject') {
            await http.post(`/duplicates/${item.id}/reject`);
            pairs.value = pairs.value.filter((p) => p.id !== item.id);
            toast.add({ severity: 'success', summary: 'Kept as two businesses', detail: 'This pair will not be suggested again.', life: 3000 });
        } else {
            await http.post(`/merges/${item.id}/undo`);
            item.undoing = true;
        }
    } catch (e) {
        const msg = e.response?.status === 409 ? e.response.data?.message : e.response?.status === 403 ? 'Your role cannot do this.' : 'Try again.';
        toast.add({ severity: 'error', summary: 'Action failed', detail: msg, life: 4000 });
        load({ silent: true });
    } finally {
        const next = { ...busy.value };
        delete next[k];
        busy.value = next;
    }
}

const time = (iso) => (iso ? new Date(iso).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '');
</script>

<template>
    <section v-if="!loading && (pairs.length || merges.length || error)" class="bezel" aria-labelledby="dupes-title">
        <div class="bezel-core p-5 sm:p-6">
            <div class="flex flex-wrap items-baseline justify-between gap-2">
                <h2 id="dupes-title" class="flex items-center gap-2 text-[15px] font-semibold tracking-tight">
                    <PhCopySimple :size="17" weight="light" class="text-surface-400" /> Possible duplicates
                    <span class="tabular font-mono text-sm font-normal text-surface-500">{{ pending.length }}</span>
                </h2>
                <p class="text-xs text-surface-500">Near-certain matches are merged automatically. These need your call.</p>
            </div>

            <p v-if="error" class="mt-4 rounded-xl bg-red-500/10 px-3 py-2.5 text-sm text-red-700 dark:text-red-300" role="alert">{{ error }}</p>

            <ul v-if="pairs.length" class="mt-4 space-y-3">
                <li v-for="pair in pairs" :key="pair.id" class="rounded-2xl ring-1 ring-black/5 dark:ring-white/[0.07]">
                    <div class="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-black/5 px-4 py-2.5 text-xs text-surface-500 dark:border-white/5">
                        <span class="tabular font-mono text-surface-700 dark:text-surface-200">{{ Math.round(pair.score * 100) }}% match</span>
                        <span v-if="pair.distance_m !== null" class="flex items-center gap-1"><PhMapPin :size="12" weight="light" /> {{ Math.round(pair.distance_m) }} m apart</span>
                        <span v-if="pair.same_phone">same phone</span>
                        <span v-if="pair.same_domain">same website</span>
                        <span v-if="pair.conflict" class="rounded-full bg-amber-500/12 px-2 py-0.5 text-amber-800 dark:text-amber-300">{{ CONFLICT[pair.conflict] ?? pair.conflict }}</span>
                    </div>
                    <div class="grid gap-px sm:grid-cols-2">
                        <div v-for="side in [pair.a, pair.b]" :key="side.id" class="min-w-0 space-y-1 px-4 py-3">
                            <p class="font-medium leading-snug">{{ side.name }}</p>
                            <p class="truncate text-xs text-surface-500">{{ side.category || '—' }}<span v-if="side.address"> · {{ side.address }}</span></p>
                            <div class="flex flex-wrap gap-x-3 gap-y-1 pt-1 text-xs text-surface-600 dark:text-surface-300">
                                <span v-if="side.phone" class="tabular flex items-center gap-1 font-mono"><PhPhone :size="12" weight="light" /> {{ side.phone }}</span>
                                <span v-if="side.domain" class="flex items-center gap-1"><PhGlobe :size="12" weight="light" /> {{ side.domain }}</span>
                            </div>
                            <p class="text-[11px] text-surface-500">{{ side.sources.map((s) => SOURCE[s] ?? s).join(' + ') || 'No source' }}</p>
                        </div>
                    </div>
                    <div v-if="auth.can('leads.edit')" class="flex justify-end gap-2 border-t border-black/5 px-4 py-2.5 dark:border-white/5">
                        <template v-if="pair.status === 'merging'">
                            <span class="flex items-center gap-2 text-sm text-surface-500" aria-live="polite"><span class="h-3 w-3 animate-spin rounded-full border-2 border-primary-500 border-t-transparent" /> Merging…</span>
                        </template>
                        <template v-else>
                            <button type="button" class="ghost-btn" :disabled="!!busy[`p${pair.id}`]" @click="act('reject', pair)"><PhX :size="15" weight="light" /> Not the same</button>
                            <button type="button" class="pill-btn !h-9 !px-4 !text-sm" :disabled="!!busy[`p${pair.id}`]" @click="act('merge', pair)"><PhGitMerge :size="15" weight="light" /> Merge</button>
                        </template>
                    </div>
                </li>
            </ul>
            <p v-else-if="merges.length" class="mt-4 flex items-center gap-2 text-sm text-surface-500"><PhCheck :size="16" weight="light" class="text-emerald-500" /> Nothing waiting for review.</p>

            <div v-if="merges.length" class="mt-5 space-y-2">
                <h3 class="text-xs font-medium uppercase tracking-[0.12em] text-surface-500">Recent merges</h3>
                <ul class="divide-y divide-black/5 rounded-2xl ring-1 ring-black/5 dark:divide-white/5 dark:ring-white/[0.07]">
                    <li v-for="m in visibleMerges" :key="m.id" class="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 text-sm">
                        <div class="min-w-0">
                            <p class="truncate"><span :class="m.undone_at && 'line-through text-surface-400'">{{ m.merged_name }} → {{ m.survivor?.name ?? 'deleted lead' }}</span></p>
                            <p class="text-[11px] text-surface-500">{{ m.mode === 'auto' ? 'Automatic' : 'By you' }} · {{ time(m.created_at) }}<span v-if="m.undone_at"> · undone</span></p>
                        </div>
                        <template v-if="auth.can('leads.edit') && !m.undone_at && m.survivor">
                            <span v-if="m.undoing" class="flex items-center gap-2 text-xs text-surface-500" aria-live="polite"><span class="h-3 w-3 animate-spin rounded-full border-2 border-primary-500 border-t-transparent" /> Undoing…</span>
                            <button v-else type="button" class="ghost-btn !h-8" :disabled="!!busy[`m${m.id}`]" @click="act('undo', m)"><PhArrowCounterClockwise :size="14" weight="light" /> Undo</button>
                        </template>
                    </li>
                </ul>
                <button v-if="merges.length > 5" type="button" class="ghost-btn !h-8 text-xs" @click="showAll = !showAll">{{ showAll ? 'Show fewer' : `Show all ${merges.length}` }}</button>
            </div>
        </div>
    </section>
</template>
