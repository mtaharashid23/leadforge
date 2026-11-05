<script setup>
import { PhArrowsClockwise, PhArrowUpRight, PhCheckCircle, PhCompass, PhLightning, PhPlay, PhStack, PhWarningCircle, PhX } from '@phosphor-icons/vue';
import Column from 'primevue/column';
import DataTable from 'primevue/datatable';
import Drawer from 'primevue/drawer';
import InputNumber from 'primevue/inputnumber';
import { useToast } from 'primevue/usetoast';
import { computed, onMounted, reactive, ref } from 'vue';
import { useRouter } from 'vue-router';
import { fieldErrors, http } from '../api/http';
import StatCard from '../components/StatCard.vue';
import StatusTag from '../components/StatusTag.vue';
import { useAuthStore } from '../stores/auth';

const auth = useAuthStore();
const router = useRouter();
const toast = useToast();

const rows = ref([]);
const total = ref(0);
const stats = ref(null);
const page = ref(1);
const loading = ref(true);
const loadError = ref('');

const drawerOpen = ref(false);
const form = reactive({ steps: 10, step_seconds: 1 });
const formErrors = ref({});
const creating = ref(false);

const canRun = computed(() => auth.can('searches.run'));
const firstName = computed(() => auth.user?.name?.split(' ')[0] ?? '');

async function load() {
    loading.value = true;
    loadError.value = '';
    try {
        const { data } = await http.get('/searches', { params: { page: page.value } });
        rows.value = data.data;
        total.value = data.meta.total;
        stats.value = data.meta.stats;
    } catch {
        loadError.value = 'Could not load runs. Check that the server is up, then refresh.';
    } finally {
        loading.value = false;
    }
}

function onPage(e) {
    page.value = e.page + 1;
    load();
}

async function createDemo() {
    creating.value = true;
    formErrors.value = {};
    try {
        const { data } = await http.post('/searches', { type: 'demo', params: { ...form } });
        drawerOpen.value = false;
        toast.add({ severity: 'success', summary: 'Run queued', detail: `Run #${data.data.id} is waiting for a worker.`, life: 3000 });
        router.push({ name: 'search', params: { id: data.data.id } });
    } catch (e) {
        formErrors.value = fieldErrors(e);
        if (!Object.keys(formErrors.value).length) {
            toast.add({ severity: 'error', summary: 'Run not created', detail: e.response?.data?.message ?? 'Server error. Try again.', life: 5000 });
        }
    } finally {
        creating.value = false;
    }
}

const pct = (p) => (p?.total ? Math.round((p.done / p.total) * 100) : 0);
const ago = (iso) => {
    if (!iso) return '—';
    const s = Math.max(1, Math.round((Date.now() - new Date(iso)) / 1000));
    if (s < 60) return `${s}s ago`;
    if (s < 3600) return `${Math.round(s / 60)}m ago`;
    if (s < 86400) return `${Math.round(s / 3600)}h ago`;
    return new Date(iso).toLocaleDateString();
};

onMounted(load);
</script>

<template>
    <section class="space-y-10">
        <!-- Header -->
        <div class="flex flex-col gap-6 sm:flex-row sm:items-end sm:justify-between">
            <div class="animate-rise">
                <span class="eyebrow"><PhLightning :size="11" weight="fill" /> Workspace overview</span>
                <h1 class="mt-4 text-4xl font-semibold tracking-[-0.03em] sm:text-5xl">
                    Good to see you<span v-if="firstName">, {{ firstName }}</span>.
                </h1>
                <p class="mt-2 max-w-lg text-[15px] text-surface-500">Every run you start lands here, with live progress from the workers.</p>
            </div>
            <div class="flex items-center gap-2 animate-rise [animation-delay:80ms]">
                <button type="button" class="ghost-btn w-10 justify-center px-0" aria-label="Refresh" :disabled="loading" @click="load">
                    <PhArrowsClockwise :size="18" weight="light" :class="loading && 'animate-spin'" />
                </button>
                <!-- Phase 0 demo run: proves Laravel → Postgres queue → Python worker → live progress. -->
                <button v-if="canRun" type="button" class="pill-btn" @click="drawerOpen = true">
                    New demo run
                    <span class="pill-btn-icon"><PhArrowUpRight :size="16" weight="bold" /></span>
                </button>
            </div>
        </div>

        <!-- Bento stats -->
        <div class="grid grid-cols-2 gap-3 sm:grid-cols-6 sm:gap-4 lg:grid-cols-12">
            <div class="animate-rise col-span-2 sm:col-span-6 lg:col-span-5 [animation-delay:120ms]">
                <StatCard label="Total runs" :value="stats?.total ?? 0" hint="All time, this workspace" :icon="PhStack" accent :loading="loading && !stats" />
            </div>
            <div class="animate-rise col-span-2 sm:col-span-2 lg:col-span-3 [animation-delay:180ms]">
                <StatCard label="In progress" :value="(stats?.running ?? 0) + (stats?.queued ?? 0)" :hint="`${stats?.queued ?? 0} waiting for a worker`" :icon="PhCompass" :loading="loading && !stats" />
            </div>
            <div class="animate-rise sm:col-span-2 lg:col-span-2 [animation-delay:240ms]">
                <StatCard label="Completed" :value="stats?.done ?? 0" :icon="PhCheckCircle" :loading="loading && !stats" />
            </div>
            <div class="animate-rise sm:col-span-2 lg:col-span-2 [animation-delay:300ms]">
                <StatCard label="Failed" :value="stats?.failed ?? 0" :icon="PhWarningCircle" :loading="loading && !stats" />
            </div>
        </div>

        <!-- Runs -->
        <div class="bezel animate-rise [animation-delay:360ms]">
            <div class="bezel-core overflow-hidden">
                <div class="flex items-center justify-between px-6 pb-2 pt-5">
                    <h2 class="text-[15px] font-semibold tracking-tight">Recent runs</h2>
                    <span class="tabular text-xs text-surface-500">{{ total }} total</span>
                </div>

                <p v-if="loadError" class="mx-6 mb-4 flex items-center gap-2 rounded-xl bg-red-500/10 px-3 py-2.5 text-sm text-red-700 dark:text-red-300" role="alert">
                    <PhWarningCircle :size="18" weight="light" /> {{ loadError }}
                </p>

                <!-- Empty state -->
                <div v-if="!loading && !loadError && rows.length === 0" class="flex flex-col items-center px-6 py-16 text-center">
                    <span class="flex h-12 w-12 items-center justify-center rounded-2xl bg-primary-500/10 text-primary-600 dark:text-primary-300"><PhPlay :size="22" weight="light" /></span>
                    <h3 class="mt-4 font-semibold">No runs yet</h3>
                    <p class="mt-1 max-w-sm text-sm text-surface-500">Start a demo run to watch a worker pick it up and report progress live.</p>
                    <button v-if="canRun" type="button" class="pill-btn mt-6" @click="drawerOpen = true">
                        Start a demo run <span class="pill-btn-icon"><PhArrowUpRight :size="16" weight="bold" /></span>
                    </button>
                </div>

                <!-- Mobile: card list (no sideways scrolling) -->
                <ul v-else-if="rows.length" class="divide-y divide-black/5 sm:hidden dark:divide-white/5" :aria-busy="loading">
                    <li v-for="row in rows" :key="row.id">
                        <RouterLink :to="{ name: 'search', params: { id: row.id } }" class="flex flex-col gap-3 px-5 py-4 transition-colors duration-200 ease-[var(--ease-forge)] active:bg-primary-500/5">
                            <div class="flex items-center justify-between gap-3">
                                <span class="flex items-baseline gap-2">
                                    <span class="tabular font-mono text-[13px] text-surface-500">#{{ row.id }}</span>
                                    <span class="font-medium capitalize">{{ row.type }}</span>
                                </span>
                                <StatusTag :status="row.status" />
                            </div>
                            <div class="flex items-center gap-3">
                                <div class="h-1 flex-1 overflow-hidden rounded-full bg-black/5 dark:bg-white/[0.06]">
                                    <div class="h-full rounded-full bg-primary-500 dark:bg-primary-400" :style="{ width: pct(row.progress) + '%' }" />
                                </div>
                                <span class="tabular font-mono text-xs text-surface-500">{{ row.progress?.done ?? 0 }}/{{ row.progress?.total ?? 0 }}</span>
                                <span class="text-xs text-surface-500">{{ ago(row.created_at) }}</span>
                            </div>
                        </RouterLink>
                    </li>
                </ul>

                <div v-if="loading && !rows.length" class="space-y-4 px-5 pb-5 pt-2 sm:hidden" aria-busy="true">
                    <div v-for="i in 3" :key="i" class="h-14 animate-pulse rounded-xl bg-black/5 dark:bg-white/5" />
                </div>

                <div v-if="loading || rows.length" class="hidden sm:block">
                <DataTable
                    :value="rows"
                    :loading="loading"
                    lazy
                    :paginator="total > 20"
                    :rows="20"
                    :total-records="total"
                    data-key="id"
                    row-hover
                    class="lf-table"
                    :pt="{ bodyRow: { class: 'cursor-pointer' } }"
                    @page="onPage"
                    @row-click="(e) => router.push({ name: 'search', params: { id: e.data.id } })"
                >
                    <Column header="Run" style="width: 7rem">
                        <template #body="{ data }"><span class="tabular font-mono text-[13px] text-surface-500">#{{ data.id }}</span></template>
                    </Column>
                    <Column header="Type">
                        <template #body="{ data }"><span class="font-medium capitalize">{{ data.type }}</span></template>
                    </Column>
                    <Column header="Status">
                        <template #body="{ data }"><StatusTag :status="data.status" /></template>
                    </Column>
                    <Column header="Progress" style="min-width: 12rem">
                        <template #body="{ data }">
                            <div class="flex items-center gap-3">
                                <div class="h-1 w-28 overflow-hidden rounded-full bg-black/5 dark:bg-white/[0.06]">
                                    <div class="h-full rounded-full bg-primary-500 transition-[width] duration-700 ease-[var(--ease-forge)] dark:bg-primary-400" :style="{ width: pct(data.progress) + '%' }" />
                                </div>
                                <span class="tabular font-mono text-xs text-surface-500">{{ data.progress?.done ?? 0 }}/{{ data.progress?.total ?? 0 }}</span>
                            </div>
                        </template>
                    </Column>
                    <Column header="Started" style="width: 9rem">
                        <template #body="{ data }"><span class="text-[13px] text-surface-500" :title="data.created_at">{{ ago(data.created_at) }}</span></template>
                    </Column>
                </DataTable>
                </div>
            </div>
        </div>

        <!-- New run slide-over -->
        <Drawer v-model:visible="drawerOpen" position="right" :show-close-icon="false" class="!w-full sm:!w-[26rem]" :pt="{ root: { class: '!border-0' } }">
            <template #container="{ closeCallback }">
                <form class="flex h-full flex-col" @submit.prevent="createDemo">
                    <div class="flex items-start justify-between p-6">
                        <div>
                            <span class="eyebrow">Phase 0</span>
                            <h2 class="mt-3 text-xl font-semibold tracking-tight">New demo run</h2>
                            <p class="mt-1 text-sm text-surface-500">Counts to a number, one step at a time, so you can watch the worker report progress.</p>
                        </div>
                        <button type="button" class="ghost-btn w-9 justify-center px-0" aria-label="Close" @click="closeCallback"><PhX :size="18" weight="light" /></button>
                    </div>
                    <div class="flex-1 space-y-5 px-6">
                        <div class="space-y-1.5">
                            <label for="steps" class="text-[13px] font-medium">Steps <span class="text-surface-500">(1–100)</span></label>
                            <InputNumber v-model="form.steps" input-id="steps" :min="1" :max="100" show-buttons button-layout="horizontal" class="w-full" input-class="tabular text-center font-mono" :invalid="!!formErrors['params.steps']" />
                            <p v-if="formErrors['params.steps']" class="text-xs text-red-600 dark:text-red-400">{{ formErrors['params.steps'] }}</p>
                        </div>
                        <div class="space-y-1.5">
                            <label for="step_seconds" class="text-[13px] font-medium">Seconds per step <span class="text-surface-500">(0–5)</span></label>
                            <InputNumber v-model="form.step_seconds" input-id="step_seconds" :min="0" :max="5" :step="0.5" :max-fraction-digits="1" show-buttons button-layout="horizontal" class="w-full" input-class="tabular text-center font-mono" :invalid="!!formErrors['params.step_seconds']" />
                            <p v-if="formErrors['params.step_seconds']" class="text-xs text-red-600 dark:text-red-400">{{ formErrors['params.step_seconds'] }}</p>
                        </div>
                        <p class="rounded-xl bg-black/[0.03] px-3 py-2.5 text-xs leading-relaxed text-surface-500 dark:bg-white/[0.03]">
                            Estimated time: <span class="tabular font-mono text-surface-700 dark:text-surface-200">~{{ Math.round((form.steps || 0) * (form.step_seconds || 0)) }}s</span> once a worker picks it up.
                        </p>
                    </div>
                    <div class="flex items-center justify-end gap-2 p-6">
                        <button type="button" class="ghost-btn" @click="closeCallback">Cancel</button>
                        <button type="submit" class="pill-btn" :disabled="creating">
                            {{ creating ? 'Queuing…' : 'Start run' }}
                            <span class="pill-btn-icon"><PhPlay :size="14" weight="fill" /></span>
                        </button>
                    </div>
                </form>
            </template>
        </Drawer>
    </section>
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
.lf-table :deep(.p-datatable-tbody > tr) {
    background: transparent;
    transition: background-color 200ms var(--ease-forge);
}
.lf-table :deep(.p-datatable-tbody > tr > td) {
    padding: 0.9rem 1.5rem;
    border-color: rgb(0 0 0 / 0.05);
}
:global(.app-dark) .lf-table :deep(.p-datatable-tbody > tr > td) {
    border-color: rgb(255 255 255 / 0.05);
}
.lf-table :deep(.p-datatable-tbody > tr:hover) {
    background: rgb(217 98 44 / 0.05) !important;
}
</style>
