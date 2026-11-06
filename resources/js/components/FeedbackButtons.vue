<script setup>
import { PhQuestion, PhThumbsDown, PhThumbsUp } from '@phosphor-icons/vue';
import { useToast } from 'primevue/usetoast';
import { ref, watch } from 'vue';
import { http } from '../api/http';

/** Keep / maybe / reject a lead (spec §10). Optimistic; the score re-learns in the background. */
const props = defineProps({
    leadId: { type: Number, required: true },
    searchId: { type: Number, default: null },
    feedback: { type: Object, default: null }, // { label, reasons }
    compact: { type: Boolean, default: false },
});
const emit = defineEmits(['changed']);
const toast = useToast();

const OPTIONS = [
    { label: 'keep', text: 'Keep', icon: PhThumbsUp, on: 'bg-emerald-500/15 text-emerald-700 ring-emerald-500/40 dark:text-emerald-300' },
    { label: 'maybe', text: 'Maybe', icon: PhQuestion, on: 'bg-amber-500/15 text-amber-800 ring-amber-500/40 dark:text-amber-300' },
    { label: 'reject', text: 'Reject', icon: PhThumbsDown, on: 'bg-red-500/12 text-red-700 ring-red-500/40 dark:text-red-300' },
];
const REASONS = {
    wrong_industry: 'Wrong industry', wrong_area: 'Wrong area', too_big: 'Too big', too_small: 'Too small',
    already_has_it: 'Already has it', no_contact: 'No way to reach', closed: 'Closed', duplicate: 'Duplicate', other: 'Other',
};
const current = ref(props.feedback);
watch(() => props.feedback, (v) => (current.value = v));
const busy = ref(false);

// Clicking the active button again removes the label; reason chips only ever edit a reject.
async function send(label, reasons = [], fromReason = false) {
    const prev = current.value;
    const removing = !fromReason && prev?.label === label;
    current.value = removing ? null : { label, reasons };
    busy.value = true;
    try {
        if (removing) await http.delete(`/leads/${props.leadId}/feedback`);
        else await http.put(`/leads/${props.leadId}/feedback`, { label, reasons, search_id: props.searchId });
        emit('changed', current.value);
    } catch (e) {
        current.value = prev;
        toast.add({ severity: 'error', summary: 'Feedback not saved', detail: e.response?.status === 403 ? 'Your role cannot label leads.' : 'Try again.', life: 3500 });
    } finally {
        busy.value = false;
    }
}
function toggleReason(r) {
    const reasons = current.value?.reasons ?? [];
    send('reject', reasons.includes(r) ? reasons.filter((x) => x !== r) : [...reasons, r], true);
}
</script>

<template>
    <div :class="compact ? 'inline-flex gap-1' : 'space-y-2'">
        <div :class="compact ? 'inline-flex gap-1' : 'grid grid-cols-3 gap-1.5'" role="group" aria-label="Is this a good lead?">
            <button
                v-for="o in OPTIONS"
                :key="o.label"
                type="button"
                :disabled="busy"
                :aria-pressed="current?.label === o.label"
                :aria-label="compact ? o.text : undefined"
                :title="compact ? o.text : undefined"
                class="inline-flex items-center justify-center gap-1.5 rounded-full ring-1 ring-inset transition-colors duration-200 disabled:opacity-60"
                :class="[current?.label === o.label ? o.on : 'text-surface-500 ring-black/10 hover:text-surface-800 dark:ring-white/10 dark:hover:text-surface-100',
                         compact ? 'h-8 w-8' : 'h-9 text-[13px] font-medium']"
                @click.stop="send(o.label)"
            >
                <component :is="o.icon" :size="compact ? 15 : 16" :weight="current?.label === o.label ? 'fill' : 'light'" />
                <span v-if="!compact">{{ o.text }}</span>
            </button>
        </div>
        <div v-if="!compact && current?.label === 'reject'" class="flex flex-wrap gap-1.5" role="group" aria-label="Why not?">
            <button v-for="(text, key) in REASONS" :key="key" type="button" class="chip-toggle !h-7 !text-xs" :aria-pressed="current.reasons?.includes(key)" @click="toggleReason(key)">{{ text }}</button>
        </div>
    </div>
</template>
