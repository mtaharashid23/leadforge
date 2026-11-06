<script setup>
import { signalOf } from '../data/signals';

/** Compact pills for a lead's buying-signal kinds (table and mobile cards). */
defineProps({ kinds: { type: Array, default: () => [] } });
</script>

<template>
    <span v-if="kinds.length" class="inline-flex flex-wrap gap-1">
        <span
            v-for="k in kinds"
            :key="k"
            class="inline-flex items-center gap-1 rounded-full px-1.5 py-[3px] text-[10px] font-medium leading-none"
            :class="signalOf(k).tone"
            :title="`Buying signal: ${signalOf(k).label}`"
        >
            <component :is="signalOf(k).icon" :size="11" weight="bold" aria-hidden="true" />{{ signalOf(k).label }}
        </span>
    </span>
</template>
