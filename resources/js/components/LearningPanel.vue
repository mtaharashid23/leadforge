<script setup>
import { PhArrowClockwise, PhArrowDown, PhArrowUp, PhBrain, PhPlus } from '@phosphor-icons/vue';
import { useToast } from 'primevue/usetoast';
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { http } from '../api/http';
import { useAuthStore } from '../stores/auth';

/**
 * What LeadForge learned from your keep / maybe / reject labels (spec §10), the keep rate per score
 * tier for this search (the Phase 3 gate), and exclusions it suggests — never applied without you.
 */
const props = defineProps({
    searchId: { type: Number, required: true },
    profileId: { type: Number, default: null },
    refreshKey: { type: [Number, String], default: 0 },
});
const auth = useAuthStore();
const toast = useToast();
const data = ref(null);
const error = ref('');

async function load() {
    try {
        data.value = (await http.get('/feedback/summary', { params: { search_id: props.searchId } })).data.data;
        error.value = '';
    } catch {
        error.value = 'Could not load what LeadForge learned.';
    }
}
load();
// Re-learning runs in the worker after a short window; look again shortly after a label changes.
let timer = null;
watch(() => props.refreshKey, () => {
    load();
    clearTimeout(timer);
    timer = setTimeout(load, 40000);
});
onBeforeUnmount(() => clearTimeout(timer));

const total = computed(() => (data.value ? data.value.counts.keep + data.value.counts.maybe + data.value.counts.reject : 0));
const TIER_ORDER = ['strong', 'promising', 'plausible', 'low'];
const TIER = { strong: 'Strong', promising: 'Promising', plausible: 'Plausible', low: 'Low' };
const tiers = computed(() => TIER_ORDER.map((t) => (data.value?.tiers ?? []).find((x) => x.tier === t)).filter(Boolean));
const pct = (row) => (Number(row.labelled) ? Math.round((Number(row.keep) / Number(row.labelled)) * 100) : null);

function feature(f) {
    const [k, v] = f.split(':');
    return {
        cat: `category “${v}”`, site: v === 'none' ? 'no website' : 'has a website', tech: `built with ${v}`, booking: v === 'yes' ? 'online booking' : 'no online booking',
        rating: { none: 'no rating', low: 'rating under 3.5', mid: 'rating 3.5–4.2', high: 'rating 4.3+' }[v] ?? v,
        src: { google_maps: 'found on Google Maps', osm: 'found on OpenStreetMap', fsq: 'found on Foursquare', commoncrawl: 'found via Common Crawl' }[v] ?? v, email: 'deliverable email',
    }[k] ?? f;
}

const adding = ref('');
async function addExclusion(word) {
    adding.value = word;
    try {
        const p = (await http.get(`/profiles/${props.profileId}`)).data.data;
        await http.put(`/profiles/${props.profileId}`, { ...p, exclusions: [...new Set([...(p.exclusions ?? []), word])] });
        toast.add({ severity: 'success', summary: `“${word}” added to exclusions`, detail: 'Next searches with this profile skip it.', life: 3000 });
        data.value.model.suggested_exclusions = data.value.model.suggested_exclusions.filter((x) => x !== word);
    } catch {
        toast.add({ severity: 'error', summary: 'Not added', detail: 'Try again.', life: 3500 });
    } finally {
        adding.value = '';
    }
}
</script>

<template>
    <section class="bezel" aria-labelledby="learn-title">
        <div class="bezel-core space-y-5 p-5 sm:p-6">
            <div class="flex flex-wrap items-start justify-between gap-3">
                <div>
                    <h2 id="learn-title" class="flex items-center gap-2 text-[15px] font-semibold tracking-tight"><PhBrain :size="17" weight="light" class="text-surface-400" /> Learning from your feedback</h2>
                    <p class="mt-1 text-sm text-surface-500">
                        <template v-if="!data">Loading…</template>
                        <template v-else-if="!total">Mark leads Keep, Maybe or Reject. After 5 labels the score starts adjusting to your taste (up to ±10 points).</template>
                        <template v-else-if="data.model?.needs_contrast">{{ total }} labels, but nearly all the same. Mark a few leads Reject (or Maybe) too, so LeadForge can learn what you do not want.</template>
                        <template v-else-if="!data.model?.active">{{ total }} of 5 labels so far — scores start learning at 5.</template>
                        <template v-else>Scores now adjust using {{ data.model.labels }} labels ({{ data.model.scope === 'profile' ? 'this profile' : 'all your searches' }}).</template>
                    </p>
                </div>
                <button type="button" class="ghost-btn !h-8 text-xs" aria-label="Refresh learning summary" @click="load"><PhArrowClockwise :size="14" weight="light" /> Refresh</button>
            </div>
            <p v-if="error" class="rounded-xl bg-red-500/10 px-3 py-2 text-sm text-red-700 dark:text-red-300" role="alert">{{ error }}</p>

            <div v-if="data && total" class="grid gap-5 lg:grid-cols-2">
                <div class="space-y-2">
                    <h3 class="text-xs font-medium uppercase tracking-[0.12em] text-surface-500">Keep rate by score tier</h3>
                    <table class="w-full text-sm">
                        <thead class="sr-only"><tr><th>Tier</th><th>Labelled</th><th>Keep rate</th></tr></thead>
                        <tbody>
                            <tr v-for="t in tiers" :key="t.tier" class="border-b border-black/5 last:border-0 dark:border-white/5">
                                <td class="py-1.5">{{ TIER[t.tier] }}</td>
                                <td class="tabular py-1.5 text-right font-mono text-xs text-surface-500">{{ t.labelled }}/{{ t.leads }} labelled</td>
                                <td class="tabular w-20 py-1.5 text-right font-mono">{{ pct(t) === null ? '—' : pct(t) + '%' }}</td>
                            </tr>
                        </tbody>
                    </table>
                    <p class="text-xs text-surface-500">Goal: most leads in the top tiers are ones you keep.</p>
                </div>
                <div class="space-y-4">
                    <div v-if="data.model?.changes?.length" class="space-y-2">
                        <h3 class="text-xs font-medium uppercase tracking-[0.12em] text-surface-500">What changed</h3>
                        <ul class="space-y-1 text-sm">
                            <li v-for="c in data.model.changes" :key="c.feature" class="flex items-center gap-2">
                                <component :is="c.weight >= 0 ? PhArrowUp : PhArrowDown" :size="14" weight="bold" :class="c.weight >= 0 ? 'text-emerald-500' : 'text-red-500'" />
                                <span>{{ c.weight >= 0 ? 'Prefers' : 'Avoids' }} {{ feature(c.feature) }}</span>
                            </li>
                        </ul>
                    </div>
                    <div v-if="data.model?.suggested_exclusions?.length" class="space-y-2">
                        <h3 class="text-xs font-medium uppercase tracking-[0.12em] text-surface-500">You keep rejecting</h3>
                        <div class="flex flex-wrap gap-1.5">
                            <template v-for="w in data.model.suggested_exclusions" :key="w">
                                <button v-if="profileId && auth.can('profiles.manage')" type="button" class="chip-toggle !h-8 !text-xs" :disabled="adding === w" @click="addExclusion(w)">
                                    <PhPlus :size="12" weight="light" /> Skip “{{ w }}” in this profile
                                </button>
                                <span v-else class="rounded-full bg-black/[0.04] px-2.5 py-1 text-xs dark:bg-white/[0.06]">“{{ w }}”</span>
                            </template>
                        </div>
                        <p v-if="!profileId" class="text-xs text-surface-500">Use a niche profile to skip these automatically.</p>
                    </div>
                </div>
            </div>
        </div>
    </section>
</template>
