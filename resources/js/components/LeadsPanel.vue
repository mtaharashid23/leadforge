<script setup>
import { PhCrown, PhDownloadSimple, PhLightning, PhShoppingBag, PhEnvelopeSimple, PhGlobe, PhMagnifyingGlass, PhPaperPlaneTilt, PhPhone, PhSealCheck, PhSparkle, PhStar, PhWhatsappLogo } from '@phosphor-icons/vue';
import { useToast } from 'primevue/usetoast';
import Column from 'primevue/column';
import DataTable from 'primevue/datatable';
import Select from 'primevue/select';
import { computed, reactive, ref, watch } from 'vue';
import { http } from '../api/http';
import { useAuthStore } from '../stores/auth';
import SignalBadges from './SignalBadges.vue';
import FeedbackButtons from './FeedbackButtons.vue';
import LeadDrawer from './LeadDrawer.vue';
import VerdictBadge from './VerdictBadge.vue';

/** Leads of one search: filters, sort, paging, export, and the lead drawer. Reloads while the search runs. */
const props = defineProps({
    searchId: { type: Number, required: true },
    refreshKey: { type: [Number, String], default: 0 },
    openRequest: { type: Object, default: null }, // { id, at } from the map: open that lead's drawer
    scheduled: { type: Boolean, default: false }, // a run of a saved search: offer "new this run"
});

const emit = defineEmits(['feedback']);
const toast = useToast();
// Send the filtered leads to one of the workspace's integrations (webhook, Sheets, HubSpot, Pipedrive, Instantly).
const integrations = ref([]);
const sendOpen = ref(false);
const pushing = ref(false);
http.get('/integrations').then(({ data }) => (integrations.value = data.data.filter((i) => i.active))).catch(() => {});
async function push(i) {
    sendOpen.value = false;
    pushing.value = true;
    try {
        const { data } = await http.post(`/searches/${props.searchId}/push`, { ...params.value, page: undefined, integration_id: i.id });
        toast.add({ severity: 'success', summary: `Sent to ${i.name}`, detail: data.data.message, life: 4000 });
    } catch (e) {
        toast.add({ severity: 'error', summary: `Not sent to ${i.name}`, detail: e.response?.data?.data?.message ?? 'Try again.', life: 5000 });
    } finally {
        pushing.value = false;
    }
}
const auth = useAuthStore();
const rows = ref([]);
const total = ref(0);
const page = ref(1);
const loading = ref(true);
const error = ref('');
const openId = ref(null);

const BOOLS = ['has_email', 'deliverable_email', 'has_phone', 'verified_phone', 'has_whatsapp', 'has_website'];
const filters = reactive({ ...Object.fromEntries(BOOLS.map((k) => [k, false])), new_only: false, has_signal: false, shopify: false, min_rating: false, top_tier: false, q: '', sort: '-score' });
const SORTS = [
    { label: 'Best score', value: '-score' },
    { label: 'Highest rated', value: '-rating' },
    { label: 'Most reviews', value: '-review_count' },
    { label: 'Name A–Z', value: 'name' },
];
const chips = [
    { key: 'top_tier', label: 'Top leads', icon: PhCrown },
    { key: 'has_signal', label: 'Buying signal', icon: PhLightning },
    { key: 'shopify', label: 'Shopify store', icon: PhShoppingBag },
    { key: 'has_email', label: 'Email', icon: PhEnvelopeSimple },
    { key: 'deliverable_email', label: 'Deliverable email', icon: PhSealCheck },
    { key: 'has_phone', label: 'Phone', icon: PhPhone },
    { key: 'verified_phone', label: 'Verified phone', icon: PhSealCheck },
    { key: 'has_whatsapp', label: 'WhatsApp', icon: PhWhatsappLogo },
    { key: 'has_website', label: 'Website', icon: PhGlobe },
    { key: 'min_rating', label: '4★ and up', icon: PhStar },
];

const params = computed(() => {
    const p = { sort: filters.sort, page: page.value };
    for (const c of BOOLS) if (filters[c]) p[c] = 1;
    if (filters.min_rating) p.min_rating = 4;
    if (filters.top_tier) p.tier = ['strong', 'promising'];
    if (filters.new_only) p.new_only = 1;
    if (filters.has_signal) p.signal = 'any';
    if (filters.shopify) p.platform = 'shopify';
    if (filters.q.trim()) p.q = filters.q.trim();
    return p;
});
const exportHref = (format) => {
    const p = new URLSearchParams({ format });
    for (const [k, v] of Object.entries(params.value)) {
        if (k === 'page') continue;
        if (Array.isArray(v)) v.forEach((x) => p.append(`${k}[]`, x));
        else p.set(k, v);
    }
    return `/api/v1/searches/${props.searchId}/export?${p}`;
};

let seq = 0;
async function load({ silent = false } = {}) {
    const mine = ++seq;
    if (!silent) loading.value = true;
    error.value = '';
    try {
        const { data } = await http.get(`/searches/${props.searchId}/leads`, { params: params.value });
        if (mine !== seq) return;
        rows.value = data.data;
        total.value = data.meta.total;
    } catch {
        if (mine === seq) error.value = 'Could not load leads. Refresh to try again.';
    } finally {
        if (mine === seq) loading.value = false;
    }
}

let qTimer;
watch(() => filters.q, () => {
    clearTimeout(qTimer);
    qTimer = setTimeout(() => ((page.value = 1), load()), 350);
});
watch(() => [filters.sort, filters.min_rating, filters.top_tier, filters.new_only, filters.has_signal, filters.shopify, ...BOOLS.map((k) => filters[k])], () => {
    page.value = 1;
    load();
});
watch(() => props.refreshKey, () => load({ silent: true }));
watch(() => props.openRequest, (r) => r && (openId.value = r.id), { immediate: true }); // also a request present at mount (?lead=)
load();

function onPage(e) {
    page.value = e.page + 1;
    load();
}
function onChanged({ id, status }) {
    const r = rows.value.find((x) => x.id === id);
    if (r) r.status = status;
}
function onFeedback(id, fb) {
    const r = rows.value.find((x) => x.id === id);
    if (r) r.feedback = fb;
    emit('feedback');
}
function onRemoved(id) {
    rows.value = rows.value.filter((x) => x.id !== id);
    total.value = Math.max(0, total.value - 1);
}

// The lead's own `email` is the verifier's pick (best verdict, published only); guesses never show here.
const contactsOf = (r) => ({
    email: r.email,
    whatsapp: r.contacts?.some((c) => c.kind === 'whatsapp'),
});
const TIER = { strong: 'Strong', promising: 'Promising', plausible: 'Plausible', low: 'Low' };
const visibleChips = computed(() => (props.scheduled ? [{ key: 'new_only', label: 'New this run', icon: PhSparkle }, ...chips] : chips));
const anyFilter = computed(() => visibleChips.value.some((c) => filters[c.key]) || filters.q.trim());
</script>

<template>
    <div class="bezel">
        <div class="bezel-core overflow-hidden">
            <!-- Toolbar -->
            <div class="space-y-4 p-5 sm:p-6">
                <div class="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                    <h2 class="text-[15px] font-semibold tracking-tight">Leads <span class="tabular ml-1 font-mono text-sm font-normal text-surface-500">{{ total }}</span></h2>
                    <div class="flex flex-wrap items-center gap-2">
                        <div class="relative w-full sm:w-auto">
                            <PhMagnifyingGlass :size="16" weight="light" class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-surface-400" />
                            <input v-model="filters.q" type="search" class="lf-input h-9 w-full !pl-9 sm:w-52" placeholder="Search name, category, address" aria-label="Search leads" />
                        </div>
                        <Select v-model="filters.sort" :options="SORTS" option-label="label" option-value="value" class="h-9 w-40" aria-label="Sort leads" />
                        <template v-if="auth.can('exports.run')">
                            <div v-if="integrations.length" class="relative">
                                <button type="button" class="ghost-btn ring-1 ring-black/10 dark:ring-white/10" :disabled="!total || pushing" aria-haspopup="menu" :aria-expanded="sendOpen" @click="sendOpen = !sendOpen">
                                    <PhPaperPlaneTilt :size="16" weight="light" /> {{ pushing ? 'Sending…' : 'Send to' }}
                                </button>
                                <ul v-if="sendOpen" class="glass absolute right-0 top-11 z-30 w-56 rounded-2xl p-1.5 shadow-xl" role="menu">
                                    <li v-for="i in integrations" :key="i.id" role="none">
                                        <button type="button" role="menuitem" class="w-full rounded-xl px-3 py-2 text-left text-sm hover:bg-primary-500/10" @click="push(i)">{{ i.name }} <span class="text-xs text-surface-500">· {{ total > 1000 ? 'first 1000' : total }} leads</span></button>
                                    </li>
                                </ul>
                            </div>
                            <a :href="exportHref('csv')" class="ghost-btn ring-1 ring-black/10 dark:ring-white/10" :class="!total && 'pointer-events-none opacity-50'" :aria-disabled="!total"><PhDownloadSimple :size="16" weight="light" /> CSV</a>
                            <a :href="exportHref('xlsx')" class="ghost-btn ring-1 ring-black/10 dark:ring-white/10" :class="!total && 'pointer-events-none opacity-50'" :aria-disabled="!total"><PhDownloadSimple :size="16" weight="light" /> Excel</a>
                        </template>
                    </div>
                </div>
                <div class="flex flex-wrap gap-2" role="group" aria-label="Filters">
                    <button v-for="c in visibleChips" :key="c.key" type="button" class="chip-toggle !h-8" :aria-pressed="filters[c.key]" @click="filters[c.key] = !filters[c.key]">
                        <component :is="c.icon" :size="14" weight="light" /> {{ c.label }}
                    </button>
                </div>
            </div>

            <p v-if="error" class="mx-6 mb-4 rounded-xl bg-red-500/10 px-3 py-2.5 text-sm text-red-700 dark:text-red-300" role="alert">{{ error }}</p>

            <!-- Empty -->
            <div v-else-if="!loading && !rows.length" class="px-6 pb-14 pt-6 text-center">
                <p class="font-medium">{{ anyFilter ? 'No leads match these filters' : 'No leads yet' }}</p>
                <p class="mt-1 text-sm text-surface-500">{{ anyFilter ? 'Turn off a filter to see more.' : 'They appear here as soon as the workers find them.' }}</p>
            </div>

            <!-- Mobile cards -->
            <ul v-if="rows.length" class="divide-y divide-black/5 border-t border-black/5 sm:hidden dark:divide-white/5 dark:border-white/5">
                <li v-for="r in rows" :key="r.id">
                    <button type="button" class="flex w-full flex-col gap-2 px-5 py-4 text-left active:bg-primary-500/5" @click="openId = r.id">
                        <div class="flex items-start justify-between gap-3">
                            <span class="font-medium leading-snug">{{ r.name }}</span>
                            <span class="flex shrink-0 items-center gap-1.5">
                                <span v-if="r.tier && r.tier !== 'low'" class="text-[11px] text-surface-500">{{ TIER[r.tier] }}</span>
                                <span class="tabular rounded-md bg-primary-500/12 px-1.5 py-0.5 font-mono text-xs text-primary-700 dark:text-primary-300">{{ r.score }}</span>
                            </span>
                        </div>
                        <p class="truncate text-xs text-surface-500">{{ r.category || '—' }}<span v-if="r.rating"> · ★ {{ r.rating }}</span></p>
                        <SignalBadges v-if="r.signal_kinds?.length" :kinds="r.signal_kinds" />
                        <div class="flex flex-wrap gap-x-3 gap-y-1 text-xs text-surface-600 dark:text-surface-300">
                            <span v-if="contactsOf(r).email" class="flex min-w-0 items-center gap-1"><PhEnvelopeSimple :size="13" weight="light" class="shrink-0" /> <span class="truncate">{{ contactsOf(r).email }}</span> <VerdictBadge :verdict="r.email_verdict" compact /></span>
                            <span v-if="r.phone" class="flex items-center gap-1"><PhPhone :size="13" weight="light" /> {{ r.phone }} <VerdictBadge v-if="r.phone_verdict === 'verified'" verdict="verified" compact /></span>
                            <span v-if="contactsOf(r).whatsapp" class="flex items-center gap-1 text-emerald-600 dark:text-emerald-400"><PhWhatsappLogo :size="13" weight="light" /> WhatsApp</span>
                        </div>
                    </button>
                </li>
            </ul>

            <!-- Desktop table -->
            <div v-if="loading || rows.length" class="hidden border-t border-black/5 sm:block dark:border-white/5">
                <DataTable
                    :value="rows"
                    :loading="loading"
                    lazy
                    :paginator="total > 50"
                    :rows="50"
                    :total-records="total"
                    :first="(page - 1) * 50"
                    data-key="id"
                    row-hover
                    class="lf-table"
                    :pt="{ bodyRow: { class: 'cursor-pointer' } }"
                    @page="onPage"
                    @row-click="(e) => (openId = e.data.id)"
                >
                    <Column header="Business" style="min-width: 14rem">
                        <template #body="{ data }">
                            <button type="button" class="text-left font-medium leading-snug hover:text-primary-600 focus-visible:text-primary-600 dark:hover:text-primary-300" @click.stop="openId = data.id">{{ data.name }}</button>
                            <p class="mt-0.5 truncate text-xs text-surface-500" style="max-width: 22rem">{{ data.category || '—' }}<span v-if="data.address"> · {{ data.address }}</span></p>
                            <SignalBadges v-if="data.signal_kinds?.length" :kinds="data.signal_kinds" class="mt-1" />
                        </template>
                    </Column>
                    <Column header="Contact" style="min-width: 13rem">
                        <template #body="{ data }">
                            <p v-if="contactsOf(data).email" class="flex items-center gap-1.5 text-[13px]"><PhEnvelopeSimple :size="14" weight="light" class="shrink-0 text-surface-400" /> <span class="truncate" style="max-width: 15rem">{{ contactsOf(data).email }}</span> <VerdictBadge :verdict="data.email_verdict" compact /></p>
                            <p v-if="data.phone" class="flex items-center gap-1.5 text-xs text-surface-600 dark:text-surface-300"><PhPhone :size="14" weight="light" class="text-surface-400" /> <span class="tabular font-mono">{{ data.phone }}</span>
                                <PhWhatsappLogo v-if="contactsOf(data).whatsapp" :size="14" weight="fill" class="text-emerald-500" aria-label="WhatsApp" />
                                <VerdictBadge v-if="data.phone_verdict === 'verified'" verdict="verified" compact /></p>
                            <p v-if="!contactsOf(data).email && !data.phone" class="text-xs text-surface-500">{{ data.enrich_status === 'pending' ? 'Checking…' : '—' }}</p>
                            <p class="mt-0.5 flex items-center gap-1.5 text-xs" :class="data.domain ? 'text-surface-600 dark:text-surface-300' : 'text-surface-400'">
                                <PhGlobe :size="14" weight="light" class="shrink-0 text-surface-400" /> <span class="truncate" style="max-width: 15rem">{{ data.domain || 'No website' }}</span>
                            </p>
                        </template>
                    </Column>
                    <Column header="Rating" style="width: 6rem" header-class="hidden xl:table-cell" body-class="hidden xl:table-cell">
                        <template #body="{ data }"><span v-if="data.rating" class="tabular flex items-center gap-1 font-mono text-[13px]"><PhStar :size="13" weight="fill" class="text-amber-400" /> {{ data.rating }}</span><span v-else class="text-surface-500">—</span></template>
                    </Column>
                    <Column v-if="auth.can('leads.edit')" header="Keep?" style="width: 7rem" header-class="hidden lg:table-cell" body-class="hidden lg:table-cell">
                        <template #body="{ data }">
                            <FeedbackButtons :lead-id="data.id" :search-id="searchId" :feedback="data.feedback" compact @changed="(fb) => onFeedback(data.id, fb)" />
                        </template>
                    </Column>
                    <Column header="Score" style="width: 7.5rem">
                        <template #body="{ data }">
                            <div class="flex items-center gap-2">
                                <span class="tabular w-7 font-mono text-[13px]">{{ data.score }}</span>
                                <div class="h-1 w-10 overflow-hidden rounded-full bg-black/5 dark:bg-white/[0.06]"><div class="h-full rounded-full bg-primary-500 dark:bg-primary-400" :style="{ width: data.score + '%' }" /></div>
                            </div>
                            <p v-if="data.tier" class="mt-1 text-[11px] text-surface-500">{{ TIER[data.tier] }}<span v-if="data.score_confidence !== null && data.score_confidence < 0.6"> · provisional</span></p>
                        </template>
                    </Column>
                </DataTable>
            </div>

            <!-- Mobile pager -->
            <div v-if="total > 50" class="flex items-center justify-between border-t border-black/5 px-5 py-3 text-sm sm:hidden dark:border-white/5">
                <button type="button" class="ghost-btn" :disabled="page === 1" @click="(page--, load())">Previous</button>
                <span class="tabular font-mono text-xs text-surface-500">{{ page }} / {{ Math.ceil(total / 50) }}</span>
                <button type="button" class="ghost-btn" :disabled="page * 50 >= total" @click="(page++, load())">Next</button>
            </div>
        </div>
    </div>

    <LeadDrawer :lead-id="openId" :search-id="searchId" @close="openId = null" @changed="onChanged" @removed="onRemoved" @feedback="onFeedback" />
</template>

<style scoped>
.lf-table :deep(.p-datatable-thead > tr > th) {
    background: transparent;
    font-size: 11px;
    font-weight: 500;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--p-surface-500);
    padding: 0.75rem 1.25rem;
}
.lf-table :deep(.p-datatable-tbody > tr) { background: transparent; transition: background-color 200ms var(--ease-forge); }
.lf-table :deep(.p-datatable-tbody > tr > td) { padding: 0.85rem 1.25rem; border-color: rgb(0 0 0 / 0.05); vertical-align: top; }
:global(.app-dark) .lf-table :deep(.p-datatable-tbody > tr > td) { border-color: rgb(255 255 255 / 0.05); }
.lf-table :deep(.p-datatable-tbody > tr:hover) { background: rgb(217 98 44 / 0.05) !important; }
</style>
