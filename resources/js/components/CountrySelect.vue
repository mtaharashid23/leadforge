<script setup>
import Select from 'primevue/select';
import { COUNTRIES } from '../data/countries';

/** Searchable country picker (ISO alpha-2 value, English name label). */
defineProps({
    modelValue: { type: String, default: '' },
    inputId: { type: String, default: 'country' },
    invalid: { type: Boolean, default: false },
});
defineEmits(['update:modelValue']);
</script>

<template>
    <Select
        :model-value="modelValue"
        :options="COUNTRIES"
        option-label="name"
        option-value="code"
        filter
        auto-filter-focus
        :filter-fields="['name', 'code']"
        filter-placeholder="Search country"
        placeholder="Choose a country"
        :input-id="inputId"
        :invalid="invalid"
        class="w-full"
        scroll-height="18rem"
        reset-filter-on-hide
        @update:model-value="(v) => $emit('update:modelValue', v)"
    >
        <template #value="{ value, placeholder }">
            <span v-if="value" class="flex items-center gap-2">
                <span class="tabular rounded-md bg-black/[0.05] px-1.5 py-0.5 font-mono text-[11px] text-surface-600 dark:bg-white/[0.06] dark:text-surface-300">{{ value }}</span>
                {{ COUNTRIES.find((c) => c.code === value)?.name ?? value }}
            </span>
            <span v-else class="text-surface-400">{{ placeholder }}</span>
        </template>
        <template #option="{ option }">
            <span class="flex w-full items-center justify-between gap-3">
                <span>{{ option.name }}</span>
                <span class="tabular font-mono text-xs text-surface-500">{{ option.code }}</span>
            </span>
        </template>
        <template #emptyfilter><span class="text-sm text-surface-500">No country matches</span></template>
    </Select>
</template>
