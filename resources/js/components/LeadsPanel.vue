<script setup>
import { PhCrown, PhDownloadSimple, PhEnvelopeSimple, PhGlobe, PhMagnifyingGlass, PhPhone, PhSealCheck, PhStar, PhWhatsappLogo } from '@phosphor-icons/vue';
import Column from 'primevue/column';
import DataTable from 'primevue/datatable';
import Select from 'primevue/select';
import { computed, reactive, ref, watch } from 'vue';
import { http } from '../api/http';
import { useAuthStore } from '../stores/auth';
import LeadDrawer from './LeadDrawer.vue';
import VerdictBadge from './VerdictBadge.vue';

/** Leads of one search: filters, sort, paging, export, and the lead drawer. Reloads while the search runs. */
const props = defineProps({
    searchId: { type: Number, required: true },
    refreshKey: { type: [Number, String], default: 0 },
    openRequest: { type: Object, default: null }, // { id, at } from the map: open that lead's drawer
});

const auth = useAuthStore();
const rows = ref([]);
const total = ref(0);
const page = ref(1);
const loading = ref(true);
const error = ref('');
const openId = ref(null);

const BOOLS = ['has_email', 'deliverable_email', 'has_phone', 'verified_phone', 'has_whatsapp', 'has_website'];
const filters = reactive({ ...Object.fromEntries(BOOLS.map((k) => [k, false])), min_rating: false, top_tier: false, q: '', sort: '-score' });
const SORTS = [
    { label: 'Best score', value: '-score' },
    { label: 'Highest rated', value: '-rating' },
    { label: 'Most reviews', value: '-review_count' },
    { label: 'Name A–Z', value: 'name' },
];
const chips = [
    { key: 'top_tier', label: 'Top leads', icon: PhCrown },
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
watch(() => [filters.sort, filters.min_rating, filters.top_tier, ...BOOLS.map((k) => filters[k])], () => {
    page.value = 1;
    load();
});
watch(() => props.refreshKey, () => load({ silent: true }));
watch(() => props.openRequest, (r) => r && (openId.value = r.id));
load();

function onPage(e) {
    page.value = e.page + 1;
    load();
}
function onChanged({ id, status }) {
    const r = rows.value.find((x) => x.id === id);
    if (r) r.status = status;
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
const anyFilter = computed(() => chips.some((c) => filters[c.key]) || filters.q.trim());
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
                            <input v-model="filters.q" type="search" class="lf-input h-9 w-full !pl-9 sm:w-52" placeholder="Search name or address" aria-label="Search leads" />
                        </div>
                        <Select v-model="filters.sort" :options="SORTS" option-label="label" option-value="value" class="h-9 w-40" aria-label="Sort leads" />
                        <template v-if="auth.can('exports.run')">
                            <a :href="exportHref('csv')" class="ghost-btn ring-1 ring-black/10 dark:ring-white/10" :class="!total && 'pointer-events-none opacity-50'" :aria-disabled="!total"><PhDownloadSimple :size="16" weight="light" /> CSV</a>
                            <a :href="exportHref('xlsx')" class="ghost-btn ring-1 ring-black/10 dark:ring-white/10" :class="!total && 'pointer-events-none opacity-50'" :aria-disabled="!total"><PhDownloadSimple :size="16" weight="light" /> Excel</a>
                        </template>
                    </div>
                </div>
                <div class="flex flex-wrap gap-2" role="group" aria-label="Filters">
                    <button v-for="c in chips" :key="c.key" type="button" class="chip-toggle !h-8" :aria-pressed="filters[c.key]" @click="filters[c.key] = !filters[c.key]">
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
                        </template>
                    </Column>
                    <Column header="Contact" style="min-width: 13rem">
                        <template #body="{ data }">
                            <p v-if="contactsOf(data).email" class="flex items-center gap-1.5 text-[13px]"><PhEnvelopeSimple :size="14" weight="light" class="shrink-0 text-surface-400" /> <span class="truncate" style="max-width: 15rem">{{ contactsOf(data).email }}</span> <VerdictBadge :verdict="data.email_verdict" compact /></p>
                            <p v-if="data.phone" class="flex items-center gap-1.5 text-xs text-surface-600 dark:text-surface-300"><PhPhone :size="14" weight="light" class="text-surface-400" /> <span class="tabular font-mono">{{ data.phone }}</span>
                                <PhWhatsappLogo v-if="contactsOf(data).whatsapp" :size="14" weight="fill" class="text-emerald-500" aria-label="WhatsApp" />
                                <VerdictBadge v-if="data.phone_verdict === 'verified'" verdict="verified" compact /></p>
                            <p v-if="!contactsOf(data).email && !data.phone" class="text-xs text-surface-500">{{ data.enrich_status === 'pending' ? 'Checking…' : '—' }}</p>
                        </template>
                    </Column>
                    <Column header="Website" style="width: 11rem" header-class="hidden xl:table-cell" body-class="hidden xl:table-cell">
                        <template #body="{ data }"><span class="block truncate text-[13px]" :class="!data.domain && 'text-surface-500'" style="max-width: 10rem">{{ data.domain || 'None' }}</span></template>
                    </Column>
                    <Column header="Rating" style="width: 6rem" header-class="hidden lg:table-cell" body-class="hidden lg:table-cell">
                        <template #body="{ data }"><span v-if="data.rating" class="tabular flex items-center gap-1 font-mono text-[13px]"><PhStar :size="13" weight="fill" class="text-amber-400" /> {{ data.rating }}</span><span v-else class="text-surface-500">—</span></template>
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

    <LeadDrawer :lead-id="openId" @close="openId = null" @changed="onChanged" @removed="onRemoved" />
</template>

<style scoped>
.lf-table :deep(.p-datatable-thead > tr > th) {
    background: transparent;
    font-size: 11px;
    font-weight: 500;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--p-surface-500);
    padding: 0.75rem 1.5rem;
}
.lf-table :deep(.p-datatable-tbody > tr) { background: transparent; transition: background-color 200ms var(--ease-forge); }
.lf-table :deep(.p-datatable-tbody > tr > td) { padding: 0.85rem 1.5rem; border-color: rgb(0 0 0 / 0.05); vertical-align: top; }
:global(.app-dark) .lf-table :deep(.p-datatable-tbody > tr > td) { border-color: rgb(255 255 255 / 0.05); }
.lf-table :deep(.p-datatable-tbody > tr:hover) { background: rgb(217 98 44 / 0.05) !important; }
</style>
