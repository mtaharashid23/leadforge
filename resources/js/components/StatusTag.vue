<script setup>
import { computed } from 'vue';

const props = defineProps({ status: { type: String, required: true } });

const tone = computed(
    () =>
        ({
            queued: 'bg-surface-500/10 text-surface-600 dark:text-surface-300 [--dot:var(--color-zinc-400)]',
            running: 'bg-primary-500/10 text-primary-700 dark:text-primary-300 [--dot:var(--p-primary-400)]',
            done: 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 [--dot:var(--color-emerald-400)]',
            failed: 'bg-red-500/10 text-red-700 dark:text-red-300 [--dot:var(--color-red-400)]',
            cancelled: 'bg-amber-500/10 text-amber-700 dark:text-amber-300 [--dot:var(--color-amber-400)]',
        })[props.status] ?? '',
);
</script>

<template>
    <span class="inline-flex items-center gap-1.5 rounded-md px-2 py-0.5 text-xs font-medium capitalize" :class="tone">
        <span class="h-1.5 w-1.5 rounded-full bg-[var(--dot)]" :class="{ 'animate-pulse-dot': status === 'running' }" aria-hidden="true" />
        {{ status }}
    </span>
</template>
