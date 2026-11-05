<script setup>
defineProps({
    label: { type: String, required: true },
    value: { type: [Number, String], default: '—' },
    hint: { type: String, default: '' },
    icon: { type: [Object, Function], required: true },
    accent: { type: Boolean, default: false },
    loading: { type: Boolean, default: false },
});
</script>

<template>
    <div class="bezel h-full">
        <div class="bezel-core flex h-full flex-col justify-between gap-4 p-4 sm:gap-6 sm:p-5" :class="accent && 'relative overflow-hidden'">
            <div class="flex items-center justify-between">
                <span class="text-[13px] text-surface-500">{{ label }}</span>
                <span class="flex h-8 w-8 items-center justify-center rounded-[0.6rem]" :class="accent ? 'bg-primary-500/15 text-primary-600 dark:text-primary-300' : 'bg-black/[0.04] text-surface-500 dark:bg-white/[0.05]'">
                    <component :is="icon" :size="17" weight="light" />
                </span>
            </div>
            <div>
                <div v-if="loading" class="h-9 w-16 animate-pulse rounded-lg bg-black/5 dark:bg-white/5" />
                <p v-else class="tabular font-mono text-3xl font-medium sm:text-4xl tracking-tight" :class="accent && 'text-primary-600 dark:text-primary-400'">{{ value }}</p>
                <p v-if="hint" class="mt-1 text-xs text-surface-500">{{ hint }}</p>
            </div>
            <div v-if="accent" class="pointer-events-none absolute -bottom-16 -right-16 h-40 w-40 rounded-full bg-primary-500/15 blur-3xl" aria-hidden="true" />
        </div>
    </div>
</template>
