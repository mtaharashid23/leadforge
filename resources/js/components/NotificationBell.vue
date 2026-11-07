<script setup>
import { PhBell } from '@phosphor-icons/vue';
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { http } from '../api/http';
import { signalOf } from '../data/signals';

/**
 * Scheduled runs that found new businesses you have not opened yet, and changes on leads in your pipeline
 * (website rebuilt, new contacts, offline, hiring). Polls every 2 minutes.
 */
const route = useRoute();
const router = useRouter();
const items = ref([]);
const changes = ref([]);
const open = ref(false);
const root = ref(null);
let timer = null;
const count = computed(() => items.value.length + changes.value.length);

async function load() {
    try {
        const { data } = await http.get('/notifications');
        items.value = data.data;
        changes.value = data.changes ?? [];
    } catch {
        /* the bell is a convenience; the overview and pipeline show everything anyway */
    }
}
async function openChange(c) {
    changes.value = changes.value.filter((x) => x.signal_id !== c.signal_id);
    open.value = false;
    http.post('/notifications/seen', { signal_ids: [c.signal_id] }).catch(() => {});
    if (c.search_id) router.push({ name: 'search', params: { id: c.search_id }, query: { lead: c.business_id } });
}
async function markAllSeen() {
    const ids = changes.value.map((c) => c.signal_id);
    changes.value = [];
    if (ids.length) http.post('/notifications/seen', { signal_ids: ids }).catch(() => {});
}
function onDoc(e) {
    if (open.value && root.value && !root.value.contains(e.target)) open.value = false;
}
function onKey(e) {
    if (e.key === 'Escape') open.value = false;
}
onMounted(() => {
    load();
    timer = setInterval(load, 120000);
    document.addEventListener('click', onDoc);
    document.addEventListener('keydown', onKey);
});
onBeforeUnmount(() => {
    clearInterval(timer);
    document.removeEventListener('click', onDoc);
    document.removeEventListener('keydown', onKey);
});
watch(() => route.fullPath, () => {
    open.value = false;
    load();
});
</script>

<template>
    <div ref="root" class="relative">
        <button
            type="button"
            class="ghost-btn relative w-9 justify-center px-0"
            :aria-label="count ? `${count} notifications` : 'Notifications'"
            :aria-expanded="open"
            aria-controls="notif-panel"
            @click="open = !open"
        >
            <PhBell :size="18" weight="light" />
            <span v-if="count" class="absolute right-1 top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-primary-500 px-1 text-[10px] font-semibold text-white" aria-hidden="true">{{ count > 9 ? '9+' : count }}</span>
        </button>
        <div v-if="open" id="notif-panel" class="glass absolute right-0 top-11 z-50 max-h-[70vh] w-[min(20rem,calc(100vw-2rem))] overflow-y-auto rounded-2xl p-2 shadow-xl" role="region" aria-label="Notifications">
            <p v-if="!count" class="px-3 py-4 text-center text-sm text-surface-500">Nothing new. New businesses from scheduled searches and changes on your pipeline leads show up here.</p>

            <template v-if="changes.length">
                <div class="flex items-center justify-between px-3 pb-1 pt-1.5">
                    <p class="text-[11px] font-medium uppercase tracking-[0.12em] text-surface-500">Pipeline changes</p>
                    <button type="button" class="text-[11px] text-surface-500 underline decoration-dotted underline-offset-2 hover:text-primary-600 dark:hover:text-primary-300" @click="markAllSeen">Mark all seen</button>
                </div>
                <button v-for="c in changes" :key="c.signal_id" type="button" class="flex w-full items-start gap-2.5 rounded-xl px-3 py-2.5 text-left hover:bg-primary-500/10" @click="openChange(c)">
                    <span class="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-lg" :class="signalOf(c.kind).tone">
                        <component :is="signalOf(c.kind).icon" :size="13" weight="bold" aria-hidden="true" />
                    </span>
                    <span class="min-w-0">
                        <span class="block truncate text-sm font-medium">{{ c.name }}</span>
                        <span class="line-clamp-2 text-xs text-surface-500 [overflow-wrap:anywhere]">{{ c.summary }}</span>
                    </span>
                </button>
            </template>

            <template v-if="items.length">
                <p v-if="changes.length" class="px-3 pb-1 pt-2.5 text-[11px] font-medium uppercase tracking-[0.12em] text-surface-500">Scheduled searches</p>
                <RouterLink v-for="n in items" :key="n.search_id" :to="{ name: 'search', params: { id: n.search_id } }" class="block rounded-xl px-3 py-2.5 hover:bg-primary-500/10">
                    <p class="text-sm font-medium"><span class="text-primary-600 dark:text-primary-300">{{ n.new_count }} new</span> · {{ n.keywords.join(', ') }}</p>
                    <p class="truncate text-xs text-surface-500">{{ n.place || 'Scheduled search' }}</p>
                </RouterLink>
            </template>
        </div>
    </div>
</template>
