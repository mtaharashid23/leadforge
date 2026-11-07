<script setup>
import { PhBroadcast, PhCheckCircle, PhCompass, PhEnvelopeSimple, PhGlobe, PhInfo, PhMapPin, PhWarningCircle } from '@phosphor-icons/vue';
import { computed, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import DuplicatesPanel from './DuplicatesPanel.vue';
import LeadsMap from './LeadsMap.vue';
import LearningPanel from './LearningPanel.vue';
import LeadsPanel from './LeadsPanel.vue';
import StatusTag from './StatusTag.vue';

const props = defineProps({
    search: { type: Object, required: true },
    connected: { type: Boolean, default: false },
});

const p = computed(() => props.search.progress ?? {});
// The short dedupe step at the end shows as the last part of "Checking websites".
const stage = computed(() => (props.search.status === 'done' ? 'done' : p.value.stage === 'deduping' ? 'enriching' : p.value.stage ?? 'discovering'));
const STAGES = [
    { id: 'discovering', label: 'Finding businesses', icon: PhCompass },
    { id: 'enriching', label: 'Checking websites', icon: PhGlobe },
    { id: 'done', label: 'Ready', icon: PhCheckCircle },
];
const stageIndex = computed(() => STAGES.findIndex((s) => s.id === stage.value));
const pct = computed(() => (p.value.total ? Math.round((p.value.done / p.value.total) * 100) : 0));
// Reload the leads list when the found/enriched counts move (cheap: one request per change).
const merged = ref(0); // bumped when a merge/undo finishes so the leads list reloads
const openRequest = ref(null);
// ?lead=123 (from a change notification) opens that lead's drawer.
const route = useRoute();
watch(() => route.query.lead, (id) => id && (openRequest.value = { id: Number(id), at: Date.now() }), { immediate: true });
const labels = ref(0); // bumped on every keep/maybe/reject
const mapKey = computed(() => `${props.search.status}-${p.value.coverage?.found ?? ''}-${merged.value}-${Math.floor((p.value.found ?? 0) / 25)}`);
const refreshKey = computed(() => `${p.value.found ?? 0}-${p.value.enriched ?? 0}-${props.search.status}-${merged.value}`);
</script>

<template>
    <div class="space-y-4">
        <div class="bezel animate-rise">
            <div class="bezel-core relative overflow-hidden p-6 sm:p-7">
                <div class="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
                    <div class="min-w-0">
                        <p class="tabular font-mono text-[13px] text-surface-500">Search #{{ search.id }}</p>
                        <h1 class="mt-1 text-2xl font-semibold capitalize tracking-tight">{{ search.params.keywords.join(', ') }}</h1>
                        <p class="mt-1 flex items-center gap-1.5 truncate text-sm text-surface-500"><PhMapPin :size="15" weight="light" /> {{ search.params.place_label || `${search.params.lat}, ${search.params.lng}` }} · {{ search.params.radius_km }} km</p>
                    </div>
                    <div class="flex items-center gap-3">
                        <span v-if="connected" class="flex items-center gap-1.5 text-xs text-primary-600 dark:text-primary-300" aria-live="polite"><PhBroadcast :size="15" weight="light" /> Live</span>
                        <StatusTag :status="search.status" />
                    </div>
                </div>

                <!-- Stages -->
                <ol class="mt-7 grid grid-cols-3 gap-2" aria-label="Search stages">
                    <li v-for="(s, i) in STAGES" :key="s.id" class="flex flex-col gap-2">
                        <div class="h-1 overflow-hidden rounded-full bg-black/5 dark:bg-white/[0.06]">
                            <div class="h-full rounded-full bg-primary-500 transition-[width] duration-700 ease-[var(--ease-forge)] dark:bg-primary-400" :style="{ width: i < stageIndex || stage === 'done' ? '100%' : i === stageIndex ? Math.max(pct, 6) + '%' : '0%' }" />
                        </div>
                        <span class="flex items-center gap-1.5 text-xs" :class="i <= stageIndex ? 'text-surface-800 dark:text-surface-100' : 'text-surface-400'" :aria-current="i === stageIndex ? 'step' : undefined">
                            <component :is="s.icon" :size="14" weight="light" /> {{ s.label }}
                        </span>
                    </li>
                </ol>

                <div class="mt-6 grid grid-cols-3 gap-3">
                    <div><p class="tabular font-mono text-3xl font-medium tracking-tight">{{ p.found ?? 0 }}</p><p class="text-xs text-surface-500">businesses</p></div>
                    <div>
                        <p class="tabular font-mono text-3xl font-medium tracking-tight">{{ p.sites_checked ?? p.enriched ?? 0 }}<span v-if="p.websites != null" class="text-lg text-surface-400">/{{ p.websites }}</span></p>
                        <p class="text-xs text-surface-500">websites checked</p>
                    </div>
                    <div><p class="tabular flex items-center gap-1.5 font-mono text-3xl font-medium tracking-tight text-primary-600 dark:text-primary-400">{{ p.with_email ?? 0 }}</p><p class="flex items-center gap-1 text-xs text-surface-500"><PhEnvelopeSimple :size="12" weight="light" /> with email</p></div>
                </div>

                <p v-if="search.saved_search_id && search.status === 'done'" class="mt-5 inline-flex items-center gap-1.5 rounded-full bg-primary-500/10 px-3 py-1 text-sm text-primary-700 dark:text-primary-300">
                    Scheduled run · {{ search.new_count ?? 0 }} new {{ search.new_count === 1 ? 'business' : 'businesses' }} since last time
                </p>
                <p v-if="p.message" class="mt-5 text-sm text-surface-500" aria-live="polite">{{ p.message }}<span v-if="search.status === 'done' && p.dedupe?.auto_merged"> · {{ p.dedupe.auto_merged }} duplicate{{ p.dedupe.auto_merged === 1 ? '' : 's' }} merged</span></p>
                <p v-if="p.blocked_cells" class="mt-3 flex items-start gap-2 rounded-xl bg-amber-500/10 px-3 py-2.5 text-sm text-amber-700 dark:text-amber-300">
                    <PhWarningCircle :size="17" weight="light" class="mt-px shrink-0" /> Google asked us to slow down in {{ p.blocked_cells }} area(s). LeadForge waits 15 minutes and continues at a gentler pace; it never tries to get around a block.
                </p>
                <!-- Source notes the worker leaves (Common Crawl coverage, Companies House key problems) -->
                <p v-for="note in [p.cc_note, p.registry_note].filter(Boolean)" :key="note" class="mt-3 flex items-start gap-2 rounded-xl bg-black/[0.03] px-3 py-2.5 text-sm text-surface-600 dark:bg-white/[0.04] dark:text-surface-300">
                    <PhInfo :size="17" weight="light" class="mt-px shrink-0" /> <span class="min-w-0 [overflow-wrap:anywhere]">{{ note }}</span>
                </p>
                <p v-if="search.status === 'failed'" class="mt-3 rounded-xl bg-red-500/10 px-3 py-2.5 text-sm text-red-700 dark:text-red-300" role="alert">{{ search.error || 'The search failed.' }}</p>
                <div class="pointer-events-none absolute -right-24 -top-24 h-64 w-64 rounded-full bg-primary-500/10 blur-3xl" aria-hidden="true" />
            </div>
        </div>

        <LeadsMap :search-id="search.id" :refresh-key="mapKey" @open="(id) => (openRequest = { id, at: Date.now() })" />
        <DuplicatesPanel v-if="search.status === 'done'" :search-id="search.id" :refresh-key="search.status" @changed="merged++" />
        <LearningPanel v-if="search.status === 'done'" :search-id="search.id" :profile-id="search.params.profile?.id ?? null" :refresh-key="labels" />
        <LeadsPanel :search-id="search.id" :refresh-key="refreshKey" :open-request="openRequest" :scheduled="!!search.saved_search_id" @feedback="labels++" />
    </div>
</template>
