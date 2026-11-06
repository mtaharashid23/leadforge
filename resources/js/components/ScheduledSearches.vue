<script setup>
import { PhArrowsClockwise, PhCalendarBlank, PhPause, PhPlay, PhTrash } from '@phosphor-icons/vue';
import { useToast } from 'primevue/usetoast';
import { ref } from 'vue';
import { http } from '../api/http';
import { useAuthStore } from '../stores/auth';

/** Saved searches that re-run on a schedule; each run lists only businesses never seen before as "new". */
const auth = useAuthStore();
const toast = useToast();
const rows = ref([]);
const loaded = ref(false);
const busy = ref({});
const confirmDelete = ref(null);
const FREQ = { daily: 'Every day', weekly: 'Every week', monthly: 'Every month' };

async function load() {
    try {
        rows.value = (await http.get('/saved-searches')).data.data;
    } catch {
        rows.value = [];
    } finally {
        loaded.value = true;
    }
}
load();

const when = (iso) => (iso ? new Date(iso).toLocaleString(undefined, { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '—');

async function act(row, kind) {
    busy.value = { ...busy.value, [row.id]: kind };
    try {
        if (kind === 'toggle') await http.patch(`/saved-searches/${row.id}`, { active: !row.active });
        else if (kind === 'run') await http.post(`/saved-searches/${row.id}/run`);
        else await http.delete(`/saved-searches/${row.id}`);
        toast.add({ severity: 'success', summary: { toggle: row.active ? 'Paused' : 'Resumed', run: 'Starting within a minute', delete: 'Schedule deleted' }[kind], life: 2500 });
        confirmDelete.value = null;
        load();
    } catch {
        toast.add({ severity: 'error', summary: 'Action failed', detail: 'Try again.', life: 3500 });
    } finally {
        const next = { ...busy.value };
        delete next[row.id];
        busy.value = next;
    }
}
</script>

<template>
    <section v-if="loaded && rows.length" class="bezel" aria-labelledby="sched-title">
        <div class="bezel-core p-5 sm:p-6">
            <h2 id="sched-title" class="flex items-center gap-2 text-[15px] font-semibold tracking-tight"><PhCalendarBlank :size="17" weight="light" class="text-surface-400" /> Scheduled searches</h2>
            <ul class="mt-4 divide-y divide-black/5 dark:divide-white/5">
                <li v-for="r in rows" :key="r.id" class="flex flex-wrap items-center justify-between gap-3 py-3">
                    <div class="min-w-0">
                        <p class="flex items-center gap-2 font-medium"><span class="truncate">{{ r.name }}</span>
                            <span v-if="!r.active" class="rounded-full bg-black/[0.05] px-2 py-0.5 text-[11px] text-surface-500 dark:bg-white/[0.07]">Paused</span></p>
                        <p class="mt-0.5 text-xs text-surface-500">
                            {{ FREQ[r.frequency] }}<template v-if="r.active"> · next {{ when(r.next_run_at) }}</template>
                            <template v-if="r.last_search"> · last run:
                                <RouterLink :to="{ name: 'search', params: { id: r.last_search.id } }" class="underline-offset-2 hover:underline">
                                    {{ r.last_search.status === 'done' ? `${r.last_search.new_count ?? 0} new` : r.last_search.status }}
                                </RouterLink>
                            </template>
                        </p>
                    </div>
                    <div v-if="auth.can('searches.run')" class="flex gap-1">
                        <template v-if="confirmDelete === r.id">
                            <button type="button" class="ghost-btn !h-8" @click="confirmDelete = null">Cancel</button>
                            <button type="button" class="inline-flex h-8 items-center rounded-full bg-red-600 px-3 text-sm font-medium text-white hover:bg-red-700" :disabled="!!busy[r.id]" @click="act(r, 'delete')">Delete</button>
                        </template>
                        <template v-else>
                            <button type="button" class="ghost-btn h-8 w-8 justify-center px-0" :disabled="!!busy[r.id]" :aria-label="`Run ${r.name} now`" title="Run now" @click="act(r, 'run')"><PhArrowsClockwise :size="15" weight="light" /></button>
                            <button type="button" class="ghost-btn h-8 w-8 justify-center px-0" :disabled="!!busy[r.id]" :aria-label="`${r.active ? 'Pause' : 'Resume'} ${r.name}`" :title="r.active ? 'Pause' : 'Resume'" @click="act(r, 'toggle')">
                                <component :is="r.active ? PhPause : PhPlay" :size="15" weight="light" />
                            </button>
                            <button type="button" class="ghost-btn h-8 w-8 justify-center px-0 hover:!text-red-600" :aria-label="`Delete ${r.name}`" title="Delete" @click="confirmDelete = r.id"><PhTrash :size="15" weight="light" /></button>
                        </template>
                    </div>
                </li>
            </ul>
        </div>
    </section>
</template>
