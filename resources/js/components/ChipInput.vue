<script setup>
import { PhX } from '@phosphor-icons/vue';
import { ref } from 'vue';

/** A list of short phrases edited as chips: type, then Enter or comma. */
const model = defineModel({ type: Array, default: () => [] });
const props = defineProps({
    id: { type: String, required: true },
    max: { type: Number, default: 20 },
    placeholder: { type: String, default: 'Type and press Enter' },
    invalid: { type: Boolean, default: false },
    describedby: { type: String, default: undefined },
});
const draft = ref('');

function add() {
    const parts = draft.value.split(',').map((s) => s.trim().toLowerCase().replace(/\s+/g, ' ')).filter((s) => s.length >= 2);
    const next = [...model.value];
    for (const p of parts) if (!next.includes(p) && next.length < props.max) next.push(p);
    model.value = next;
    draft.value = '';
}
function remove(x) {
    model.value = model.value.filter((v) => v !== x);
}
function onKey(e) {
    if (e.key === 'Enter' || e.key === ',') {
        e.preventDefault();
        add();
    } else if (e.key === 'Backspace' && !draft.value && model.value.length) {
        remove(model.value[model.value.length - 1]);
    }
}
</script>

<template>
    <div
        class="flex min-h-11 flex-wrap items-center gap-1.5 rounded-xl border px-2 py-1.5 focus-within:border-primary-500 dark:bg-white/[0.03]"
        :class="invalid ? 'border-red-500' : 'border-black/10 dark:border-white/10'"
    >
        <span v-for="x in model" :key="x" class="inline-flex items-center gap-1 rounded-lg bg-primary-500/12 py-1 pl-2.5 pr-1 text-[13px] text-primary-700 dark:text-primary-300">
            {{ x }}
            <button type="button" class="rounded p-0.5 hover:bg-primary-500/20" :aria-label="`Remove ${x}`" @click="remove(x)"><PhX :size="12" weight="bold" /></button>
        </span>
        <input
            :id="id"
            v-model="draft"
            class="min-w-[8rem] flex-1 bg-transparent px-1.5 py-1 text-sm outline-none placeholder:text-surface-400"
            :placeholder="model.length >= max ? `Max ${max}` : placeholder"
            :disabled="model.length >= max"
            :aria-invalid="invalid || undefined"
            :aria-describedby="describedby"
            @keydown="onKey"
            @blur="draft.trim() && add()"
        />
    </div>
</template>
