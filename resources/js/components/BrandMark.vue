<script setup>
defineProps({ size: { type: Number, default: 28 } });
</script>

<template>
    <!-- LeadForge mark: an ember flame resting on an anvil line. -->
    <svg :width="size" :height="size" viewBox="0 0 32 32" aria-hidden="true">
        <rect width="32" height="32" rx="9" class="fill-surface-900 dark:fill-white/[0.06]" />
        <path d="M16.6 6.5c.4 3-1.3 4.6-2.9 6.2-1.4 1.4-2.7 2.8-2.7 5.1a5 5 0 0 0 10 0c0-1.6-.6-2.9-1.4-4 .1 1.3-.5 2.3-1.5 2.6.6-3.4-.2-7.2-1.5-9.9Z" class="fill-primary-400" />
        <path d="M9 24.5h14" class="stroke-primary-200" stroke-width="1.6" stroke-linecap="round" />
    </svg>
</template>
