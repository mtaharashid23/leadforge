<script setup>
import {
    PhArrowLeft,
    PhArrowRight,
    PhArrowsClockwise,
    PhCaretDown,
    PhCheck,
    PhDotsSixVertical,
    PhEnvelopeSimple,
    PhGlobeSimple,
    PhKanban,
    PhMagnifyingGlass,
    PhPhone,
    PhX,
} from '@phosphor-icons/vue';
import Menu from 'primevue/menu';
import Select from 'primevue/select';
import { useToast } from 'primevue/usetoast';
import { computed, nextTick, ref, watch } from 'vue';
import { http } from '../api/http';
import LeadDrawer from '../components/LeadDrawer.vue';
import VerdictBadge from '../components/VerdictBadge.vue';
import { useAuthStore } from '../stores/auth';

/**
 * Pipeline board across all searches. Shortlist = leads you marked Keep that nobody has contacted yet.
 * Desktop: five columns, drag a card or use its buttons. Below lg: one column at a time, picked from tabs
 * (no sideways scrolling). Every card has a one-click "next step" and a "Move" menu (keyboard friendly).
 */
const auth = useAuthStore();
const toast = useToast();
const COLUMNS = [
    { id: 'shortlist', label: 'Shortlist', hint: 'Marked Keep, not contacted yet', dot: 'bg-primary-500', next: 'contacted', nextLabel: 'Contacted', nextAria: 'Mark as contacted' },
    { id: 'contacted', label: 'Contacted', hint: 'You reached out', dot: 'bg-sky-500', next: 'replied', nextLabel: 'Replied', nextAria: 'Mark as replied' },
    { id: 'replied', label: 'Replied', hint: 'They answered', dot: 'bg-violet-500', next: 'won', nextLabel: 'Won', nextAria: 'Mark as won' },
    { id: 'won', label: 'Won', hint: 'Became a customer', dot: 'bg-emerald-500' },
    { id: 'lost', label: 'Lost', hint: 'Not going ahead', dot: 'bg-surface-400' },
];
const byId = Object.fromEntries(COLUMNS.map((c) => [c.id, c]));

const board = ref(null);
const loading = ref(true);
const error = ref('');
const q = ref('');
const searchId = ref(null);
const searches = ref([]);
const openId = ref(null);
const dragging = ref(null);
const over = ref(null);
const active = ref('shortlist'); // the column shown below lg
const canEdit = computed(() => auth.can('leads.edit'));

let seq = 0;
async function load() {
    const mine = ++seq;
    const params = {};
    if (q.value.trim()) params.q = q.value.trim();
    if (searchId.value) params.search_id = searchId.value;
    try {
        const { data } = await http.get('/pipeline', { params });
        if (mine !== seq) return;
        board.value = data.data;
        error.value = '';
    } catch {
        if (mine === seq) error.value = 'Could not load the pipeline.';
    } finally {
        if (mine === seq) loading.value = false;
    }
}
load();
let qTimer;
watch(q, () => {
    clearTimeout(qTimer);
    qTimer = setTimeout(load, 350);
});
watch(searchId, load);
function retry() {
    loading.value = true;
    load();
}

// Search filter: the latest lead searches (fails soft: the board works without it).
http.get('/searches')
    .then(({ data }) => {
        searches.value = data.data
            .filter((s) => s.type === 'leads')
            .map((s) => ({ id: s.id, label: `#${s.id} · ${(s.params?.keywords ?? []).join(', ')}${s.params?.place_label ? ` · ${s.params.place_label}` : ''}` }));
    })
    .catch(() => {});

const counts = computed(() => board.value?.counts ?? {});
const filtered = computed(() => !!(q.value.trim() || searchId.value));
const totalCards = computed(() => COLUMNS.reduce((n, c) => n + (counts.value[c.id] ?? 0), 0));

// Funnel: of everything you reached out to, how much moved on. Lost leads count as reached out.
const funnel = computed(() => {
    const c = counts.value;
    const reached = (c.contacted ?? 0) + (c.replied ?? 0) + (c.won ?? 0) + (c.lost ?? 0);
    const replied = (c.replied ?? 0) + (c.won ?? 0);
    const pct = (a, b) => (b ? `${Math.round((a / b) * 100)}%` : '—');
    return [
        { label: 'Shortlisted', value: c.shortlist ?? 0, sub: 'waiting for first contact' },
        { label: 'Reached out', value: reached, sub: 'contacted so far' },
        { label: 'Replied', value: replied, sub: `${pct(replied, reached)} reply rate` },
        { label: 'Won', value: c.won ?? 0, sub: `${pct(c.won ?? 0, reached)} of reached out` },
    ];
});

function find(id) {
    for (const col of COLUMNS) {
        const i = board.value.columns[col.id].findIndex((c) => c.id === id);
        if (i >= 0) return { col: col.id, i };
    }
    return null;
}

async function move(card, to) {
    const from = find(card.id);
    if (!from || from.col === to) return;
    // optimistic
    board.value.columns[from.col].splice(from.i, 1);
    board.value.columns[to].unshift({ ...card, status: to === 'shortlist' ? 'new' : to });
    board.value.counts[from.col]--;
    board.value.counts[to]++;
    try {
        await http.patch(`/leads/${card.id}`, { status: to === 'shortlist' ? 'new' : to });
        if (to === 'shortlist') await http.put(`/leads/${card.id}/feedback`, { label: 'keep' });
        toast.add({ severity: 'success', summary: `Moved to ${byId[to].label}`, detail: card.name, life: 2000 });
    } catch (e) {
        toast.add({ severity: 'error', summary: 'Not moved', detail: e.response?.status === 403 ? 'Your role cannot change leads.' : 'Try again.', life: 3500 });
        load();
    }
}

// The card re-renders in its new column; on desktop put keyboard focus back on it there. Below lg the
// other column is hidden, so focus stays where it was (the list you are working through).
async function moveAndKeepFocus(card, to) {
    const done = move(card, to);
    await nextTick();
    const el = document.querySelector(`[data-card-id="${card.id}"] [data-open]`);
    if (el && el.offsetParent !== null) el.focus({ preventScroll: true });
    await done;
}

// One shared popup menu for every card's "Move" button (Enter opens, arrows pick, Enter moves).
const moveMenu = ref();
const menuFor = ref(null);
const moveItems = computed(() =>
    COLUMNS.filter((c) => c.id !== menuFor.value?.col).map((c) => ({ label: c.label, dot: c.dot, command: () => moveAndKeepFocus(menuFor.value.card, c.id) })),
);
function openMove(event, card, col) {
    menuFor.value = { card, col };
    moveMenu.value.toggle(event);
}

function onDragStart(e, card, col) {
    dragging.value = { card, col };
    e.dataTransfer.effectAllowed = 'move';
    e.dataTransfer.setData('text/plain', String(card.id));
}
function onDrop(to) {
    if (dragging.value) move(dragging.value.card, to);
    dragging.value = null;
    over.value = null;
}
function clearFilters() {
    q.value = '';
    searchId.value = null;
}
</script>

<template>
    <section class="space-y-8">
        <RouterLink :to="{ name: 'searches' }" class="ghost-btn -ml-3"><PhArrowLeft :size="16" weight="light" /> Overview</RouterLink>

        <!-- Header -->
        <div class="flex flex-col gap-5 lg:flex-row lg:items-end lg:justify-between">
            <div class="min-w-0">
                <h1 class="flex items-center gap-2 text-3xl font-semibold tracking-tight"><PhKanban :size="28" weight="light" class="text-surface-400" /> Pipeline</h1>
                <p class="mt-2 max-w-xl text-sm text-surface-500">Leads you kept, from every search. Move them along as you reach out: drag a card, or use its buttons.</p>
            </div>
            <div class="flex w-full min-w-0 flex-col gap-2 sm:flex-row lg:w-auto">
                <div class="relative min-w-0 flex-1 lg:w-60 lg:flex-none">
                    <PhMagnifyingGlass :size="16" weight="light" class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-surface-400" />
                    <input v-model="q" type="search" class="lf-input h-10 w-full !pl-9" placeholder="Find a lead" aria-label="Find a lead in the pipeline" />
                </div>
                <Select
                    v-model="searchId"
                    :options="searches"
                    option-label="label"
                    option-value="id"
                    placeholder="All searches"
                    show-clear
                    class="h-10 w-full min-w-0 items-center sm:w-64"
                    :pt="{ label: { class: 'truncate' }, overlay: { class: 'max-w-[min(24rem,calc(100vw-2rem))]' } }"
                    aria-label="Only show leads from one search"
                />
            </div>
        </div>

        <!-- Funnel -->
        <div class="bezel">
            <dl class="bezel-core grid grid-cols-2 sm:grid-cols-4">
                <div
                    v-for="(f, i) in funnel"
                    :key="f.label"
                    class="min-w-0 px-5 py-4"
                    :class="[i % 2 === 1 && 'border-l border-black/5 dark:border-white/[0.06]', i >= 2 && 'border-t border-black/5 sm:border-t-0 dark:border-white/[0.06]', i === 2 && 'sm:border-l']"
                >
                    <dt class="text-xs text-surface-500">{{ f.label }}</dt>
                    <dd class="tabular mt-1 font-mono text-2xl font-medium tracking-tight">{{ loading ? '…' : f.value }}</dd>
                    <dd class="truncate text-[11px] text-surface-500">{{ loading ? ' ' : f.sub }}</dd>
                </div>
            </dl>
        </div>

        <!-- Error -->
        <div v-if="error" class="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-red-500/10 px-4 py-3 text-sm text-red-700 dark:text-red-300" role="alert">
            {{ error }}
            <button type="button" class="ghost-btn !h-8 !text-red-700 dark:!text-red-300" @click="retry"><PhArrowsClockwise :size="15" weight="light" /> Try again</button>
        </div>

        <!-- Nothing kept yet (no filter) -->
        <div v-else-if="!loading && !totalCards && !filtered" class="bezel">
            <div class="bezel-core flex flex-col items-center px-6 py-14 text-center">
                <span class="flex h-12 w-12 items-center justify-center rounded-2xl bg-primary-500/10 text-primary-600 dark:text-primary-300"><PhKanban :size="22" weight="light" /></span>
                <p class="mt-4 font-semibold">Your pipeline is empty</p>
                <p class="mt-1 max-w-md text-sm text-surface-500">Open a search and press <span class="font-medium text-surface-700 dark:text-surface-200">Keep</span> on the leads you want. They land here, ready to contact.</p>
                <RouterLink :to="{ name: 'searches' }" class="pill-btn mt-6">Go to searches <span class="pill-btn-icon"><PhArrowRight :size="16" weight="bold" /></span></RouterLink>
            </div>
        </div>

        <template v-else>
            <!-- Filter result line -->
            <div v-if="filtered && !loading" class="-mt-4 flex flex-wrap items-center gap-2 text-sm text-surface-500" aria-live="polite">
                <span>{{ totalCards }} {{ totalCards === 1 ? 'lead matches' : 'leads match' }}</span>
                <button type="button" class="ghost-btn !h-7 !px-2 text-xs" @click="clearFilters"><PhX :size="12" weight="bold" /> Clear filters</button>
            </div>

            <!-- Column tabs (below lg): one column at a time, no sideways scrolling -->
            <div class="grid grid-cols-5 gap-1 rounded-2xl bg-black/[0.04] p-1 lg:hidden dark:bg-white/[0.04]" role="group" aria-label="Pipeline column">
                <button
                    v-for="col in COLUMNS"
                    :key="col.id"
                    type="button"
                    class="relative flex min-w-0 flex-col items-center gap-0.5 rounded-xl px-0.5 py-2 text-[11px] font-medium tracking-tight transition-colors duration-200 max-[359px]:text-[10px] sm:px-1 sm:text-xs sm:tracking-normal"
                    :class="active === col.id ? 'bg-white text-surface-900 shadow-sm dark:bg-white/10 dark:text-surface-50' : 'text-surface-500 hover:text-surface-800 dark:hover:text-surface-200'"
                    :aria-pressed="active === col.id"
                    @click="active = col.id"
                >
                    <span class="flex max-w-full items-center gap-1"><span class="hidden h-1.5 w-1.5 shrink-0 rounded-full sm:block" :class="col.dot" /><span class="truncate">{{ col.label }}</span></span>
                    <span class="tabular font-mono text-[11px] text-surface-400">{{ loading ? '…' : (counts[col.id] ?? 0) }}</span>
                    <span v-if="active === col.id" class="absolute inset-x-3 bottom-1 h-0.5 rounded-full sm:hidden" :class="col.dot" aria-hidden="true" />
                </button>
            </div>

            <!-- Board -->
            <div class="grid gap-3 lg:grid-cols-5">
                <section
                    v-for="col in COLUMNS"
                    :key="col.id"
                    class="min-w-0 flex-col rounded-3xl bg-black/[0.025] p-2 ring-1 ring-black/5 transition-[box-shadow,background-color] duration-200 lg:flex dark:bg-white/[0.025] dark:ring-white/[0.06]"
                    :class="[active === col.id ? 'flex' : 'hidden', over === col.id && '!bg-primary-500/[0.06] ring-2 !ring-primary-500/50']"
                    :aria-labelledby="`col-${col.id}`"
                    @dragover.prevent="dragging && (over = col.id)"
                    @dragleave.self="over === col.id && (over = null)"
                    @drop.prevent="onDrop(col.id)"
                >
                    <header class="px-2 pb-2 pt-1.5">
                        <div class="flex items-center justify-between gap-2">
                            <h2 :id="`col-${col.id}`" class="flex min-w-0 items-center gap-2 text-sm font-semibold"><span class="h-2 w-2 shrink-0 rounded-full" :class="col.dot" /> <span class="truncate">{{ col.label }}</span></h2>
                            <span class="tabular shrink-0 rounded-full bg-black/5 px-2 py-0.5 font-mono text-[11px] text-surface-500 dark:bg-white/[0.06]">{{ loading ? '…' : (counts[col.id] ?? 0) }}</span>
                        </div>
                        <p class="mt-0.5 truncate text-[11px] text-surface-500">{{ col.hint }}</p>
                    </header>

                    <div v-if="loading" class="grid gap-2 sm:grid-cols-2 lg:grid-cols-1" aria-busy="true">
                        <div v-for="i in 3" :key="i" class="h-32 animate-pulse rounded-2xl bg-black/5 dark:bg-white/5" />
                    </div>
                    <ul v-else class="grid min-h-24 content-start gap-2 sm:grid-cols-2 lg:max-h-[calc(100dvh-24rem)] lg:min-h-48 lg:grid-cols-1 lg:overflow-y-auto lg:overscroll-contain">
                        <li
                            v-for="card in board.columns[col.id]"
                            :key="card.id"
                            :data-card-id="card.id"
                            :draggable="canEdit"
                            class="group relative min-w-0 rounded-2xl bg-[var(--p-content-background)] p-3 shadow-[0_1px_2px_rgb(0_0_0/0.04)] ring-1 ring-black/5 transition-[box-shadow,transform,opacity] duration-200 hover:shadow-[0_8px_24px_-12px_rgb(0_0_0/0.25)] hover:ring-black/10 dark:ring-white/[0.07] dark:hover:ring-white/[0.14]"
                            :class="[canEdit && 'lg:cursor-grab lg:active:cursor-grabbing', dragging?.card.id === card.id && 'scale-[0.98] opacity-50']"
                            @dragstart="onDragStart($event, card, col.id)"
                            @dragend="(dragging = null), (over = null)"
                        >
                            <div class="flex items-start gap-2">
                                <!-- The whole card opens the lead (stretched button); the footer controls sit above it. -->
                                <button
                                    type="button"
                                    data-open
                                    class="min-w-0 flex-1 text-left text-sm font-medium leading-snug [overflow-wrap:anywhere] after:absolute after:inset-0 after:rounded-2xl after:content-[''] focus-visible:outline-none focus-visible:after:outline-2 focus-visible:after:outline-offset-2 focus-visible:after:outline-[var(--p-primary-400)] group-hover:text-primary-700 dark:group-hover:text-primary-300"
                                    :aria-label="`Open ${card.name}`"
                                    @click="openId = card.id"
                                >
                                    <span class="line-clamp-2">{{ card.name }}</span>
                                </button>
                                <span
                                    class="tabular shrink-0 rounded-md px-1.5 py-0.5 font-mono text-[11px]"
                                    :class="card.score >= 80 ? 'bg-primary-500/15 text-primary-700 dark:text-primary-300' : 'bg-black/5 text-surface-600 dark:bg-white/[0.06] dark:text-surface-300'"
                                    :title="`Score ${card.score}${card.tier ? ` · ${card.tier}` : ''}`"
                                >{{ card.score }}</span>
                                <PhDotsSixVertical v-if="canEdit" :size="14" class="-mr-1 mt-0.5 hidden shrink-0 text-surface-400 opacity-0 transition-opacity group-hover:opacity-100 lg:block" aria-hidden="true" />
                            </div>
                            <p class="mt-0.5 truncate text-[11px] text-surface-500">{{ card.category || 'No category' }}</p>

                            <div class="mt-2 space-y-1 text-[11px]">
                                <p v-if="card.email" class="flex min-w-0 items-center gap-1.5">
                                    <PhEnvelopeSimple :size="12" weight="light" class="shrink-0 text-surface-400" />
                                    <span class="min-w-0 truncate" :title="card.email">{{ card.email }}</span>
                                    <VerdictBadge :verdict="card.email_verdict" compact />
                                </p>
                                <p v-if="card.phone" class="flex min-w-0 items-center gap-1.5 font-mono"><PhPhone :size="12" weight="light" class="shrink-0 text-surface-400" /> <span class="truncate">{{ card.phone }}</span></p>
                                <p v-if="card.domain" class="flex min-w-0 items-center gap-1.5 text-surface-500"><PhGlobeSimple :size="12" weight="light" class="shrink-0 text-surface-400" /> <span class="truncate" :title="card.domain">{{ card.domain }}</span></p>
                                <p v-if="!card.email && !card.phone && !card.domain" class="text-surface-400">No contact details yet</p>
                            </div>

                            <div v-if="canEdit" class="relative z-10 mt-3 flex items-center gap-1.5 border-t border-black/5 pt-2.5 dark:border-white/[0.06]">
                                <button
                                    v-if="col.next"
                                    type="button"
                                    class="inline-flex h-7 min-w-0 flex-1 items-center justify-center gap-1 rounded-lg bg-primary-500/10 px-2 text-xs font-medium text-primary-700 transition-colors duration-200 hover:bg-primary-500/20 dark:text-primary-300"
                                    :aria-label="`${col.nextAria}: ${card.name}`"
                                    :title="col.nextAria"
                                    @click="moveAndKeepFocus(card, col.next)"
                                >
                                    <PhCheck v-if="col.next === 'won'" :size="12" weight="bold" class="shrink-0" />
                                    <span class="truncate">{{ col.nextLabel }}</span>
                                    <PhArrowRight v-if="col.next !== 'won'" :size="12" weight="bold" class="shrink-0" />
                                </button>
                                <button
                                    type="button"
                                    :title="`Move to another column`"
                                    class="inline-flex h-7 shrink-0 items-center justify-center gap-1 rounded-lg px-2 text-xs text-surface-500 ring-1 ring-black/[0.08] transition-colors duration-200 hover:bg-black/5 hover:text-surface-900 dark:ring-white/[0.08] dark:hover:bg-white/[0.06] dark:hover:text-surface-50"
                                    :class="!col.next && 'flex-1'"
                                    aria-haspopup="menu"
                                    :aria-label="`Move ${card.name} to another column`"
                                    @click="openMove($event, card, col.id)"
                                >
                                    <span :class="col.next && 'lg:max-xl:hidden'">Move</span> <PhCaretDown :size="11" weight="bold" />
                                </button>
                            </div>
                        </li>

                        <li
                            v-if="!board.columns[col.id].length"
                            class="flex items-center justify-center rounded-2xl border border-dashed px-3 py-8 text-center text-xs text-surface-500 transition-colors sm:col-span-2 lg:col-span-1"
                            :class="over === col.id ? 'border-primary-500/60 text-primary-700 dark:text-primary-300' : 'border-black/10 dark:border-white/10'"
                        >
                            <template v-if="over === col.id">Drop to move here</template>
                            <template v-else-if="filtered">No matches here</template>
                            <template v-else-if="col.id === 'shortlist'">Press Keep on leads in a search to shortlist them.</template>
                            <template v-else>Nothing here yet.</template>
                        </li>
                        <li v-if="(counts[col.id] ?? 0) > board.columns[col.id].length" class="px-2 py-1 text-[11px] text-surface-500 sm:col-span-2 lg:col-span-1">
                            Top {{ board.columns[col.id].length }} by score of {{ counts[col.id] }}. Search to find the rest.
                        </li>
                    </ul>
                </section>
            </div>
        </template>

        <Menu ref="moveMenu" :model="moveItems" popup>
            <template #item="{ item, props: p }">
                <a v-bind="p.action" class="flex items-center gap-2 text-sm"><span class="h-2 w-2 rounded-full" :class="item.dot" /> {{ item.label }}</a>
            </template>
        </Menu>
        <LeadDrawer :lead-id="openId" @close="openId = null" @changed="load" @removed="load" @feedback="load" />
    </section>
</template>
