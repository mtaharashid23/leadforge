<script setup>
import { computed } from 'vue';

/** Email / phone verification verdict as a small, colour-coded pill (spec §8). */
const props = defineProps({
    verdict: { type: String, default: null },
    compact: { type: Boolean, default: false },
});

const MAP = {
    valid: { label: 'Verified', tone: 'good', hint: 'Mail server accepted this address' },
    valid_soft: { label: 'Likely', tone: 'good', hint: 'Large provider accepted it; such providers accept most addresses' },
    likely_valid: { label: 'Likely OK', tone: 'good', hint: 'Published by the business and its domain receives mail (DNS check)' },
    risky: { label: 'Risky', tone: 'warn', hint: 'Guessed, disposable or catch-all address; may bounce' },
    invalid: { label: 'Bounces', tone: 'bad', hint: 'Domain does not exist or does not receive mail' },
    unknown: { label: 'Unchecked', tone: 'muted', hint: 'Could not check right now; will retry later' },
    verified: { label: 'Verified', tone: 'good', hint: 'Same number on 2+ independent sources, or on the business’s own WhatsApp link' },
    plausible: { label: '1 source', tone: 'muted', hint: 'Valid number seen on one source' },
};
const TONES = {
    good: 'bg-emerald-500/12 text-emerald-700 dark:text-emerald-300',
    warn: 'bg-amber-500/15 text-amber-800 dark:text-amber-300',
    bad: 'bg-red-500/12 text-red-700 dark:text-red-300',
    muted: 'bg-black/[0.05] text-surface-600 dark:bg-white/[0.07] dark:text-surface-300',
};
const info = computed(() => MAP[props.verdict] ?? null);
</script>

<template>
    <span
        v-if="info"
        class="relative inline-flex shrink-0 items-center rounded-full font-medium leading-none"
        :class="[TONES[info.tone], compact ? 'px-1.5 py-[3px] text-[10px]' : 'px-2 py-1 text-[11px]']"
        :title="info.hint"
    >{{ info.label }}<span class="sr-only">: {{ info.hint }}</span></span>
</template>
