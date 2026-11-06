<script setup>
import { PhBell } from '@phosphor-icons/vue';
import { onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import { http } from '../api/http';

/** Scheduled runs that found new businesses you have not opened yet. Polls every 2 minutes. */
const route = useRoute();
const items = ref([]);
const open = ref(false);
const root = ref(null);
let timer = null;

async function load() {
    try {
        items.value = (await http.get('/notifications')).data.data;
    } catch {
        /* the bell is a convenience; the overview lists every run anyway */
    }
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
            :aria-label="items.length ? `${items.length} scheduled searches found new businesses` : 'Notifications'"
            :aria-expanded="open"
            aria-controls="notif-panel"
            @click="open = !open"
        >
            <PhBell :size="18" weight="light" />
            <span v-if="items.length" class="absolute right-1 top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-primary-500 px-1 text-[10px] font-semibold text-white" aria-hidden="true">{{ items.length }}</span>
        </button>
        <div v-if="open" id="notif-panel" class="glass absolute right-0 top-11 z-50 w-72 rounded-2xl p-2 shadow-xl" role="region" aria-label="Notifications">
            <p v-if="!items.length" class="px-3 py-4 text-center text-sm text-surface-500">Nothing new. Scheduled searches show up here when they find new businesses.</p>
            <RouterLink v-for="n in items" :key="n.search_id" :to="{ name: 'search', params: { id: n.search_id } }" class="block rounded-xl px-3 py-2.5 hover:bg-primary-500/10">
                <p class="text-sm font-medium"><span class="text-primary-600 dark:text-primary-300">{{ n.new_count }} new</span> · {{ n.keywords.join(', ') }}</p>
                <p class="truncate text-xs text-surface-500">{{ n.place || 'Scheduled search' }}</p>
            </RouterLink>
        </div>
    </div>
</template>
