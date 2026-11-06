<script setup>
import { PhArrowLeft, PhBroadcast, PhCheckCircle, PhClock, PhHourglassMedium, PhPlay, PhWarningCircle } from '@phosphor-icons/vue';
import { computed, toRef } from 'vue';
import LeadsSearchDetail from '../components/LeadsSearchDetail.vue';
import StatusTag from '../components/StatusTag.vue';
import { useLiveSearch } from '../composables/useLiveSearch';

const props = defineProps({ id: { type: Number, required: true } });
const { search, error, connected } = useLiveSearch(toRef(props, 'id'));

const percent = computed(() => {
    const p = search.value?.progress;
    return p?.total ? Math.round((p.done / p.total) * 100) : 0;
});
const time = (iso) => (iso ? new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }) : '—');
const duration = computed(() => {
    const s = search.value;
    if (!s?.started_at) return null;
    const end = s.finished_at ? new Date(s.finished_at) : new Date();
    return Math.max(0, Math.round((end - new Date(s.started_at)) / 1000));
});

const timeline = computed(() => {
    const s = search.value;
    if (!s) return [];
    return [
        { label: 'Queued', at: s.created_at, icon: PhHourglassMedium, on: true },
        { label: 'Picked up by worker', at: s.started_at, icon: PhPlay, on: !!s.started_at },
        { label: s.status === 'failed' ? 'Failed' : 'Finished', at: s.finished_at, icon: s.status === 'failed' ? PhWarningCircle : PhCheckCircle, on: !!s.finished_at },
    ];
});
</script>

<template>
    <section class="space-y-8">
        <RouterLink :to="{ name: 'searches' }" class="ghost-btn -ml-3"><PhArrowLeft :size="16" weight="light" /> Overview</RouterLink>

        <p v-if="error" class="flex items-center gap-2 rounded-xl bg-red-500/10 px-4 py-3 text-sm text-red-700 dark:text-red-300" role="alert">
            <PhWarningCircle :size="18" weight="light" /> {{ error }}
        </p>

        <!-- Skeleton -->
        <div v-else-if="!search" class="grid gap-4 lg:grid-cols-12" aria-busy="true">
            <div class="h-72 animate-pulse rounded-[1.75rem] bg-black/5 lg:col-span-8 dark:bg-white/5" />
            <div class="h-72 animate-pulse rounded-[1.75rem] bg-black/5 lg:col-span-4 dark:bg-white/5" />
        </div>

        <LeadsSearchDetail v-else-if="search.type === 'leads'" :search="search" :connected="connected" />

        <div v-else class="grid gap-4 lg:grid-cols-12">
            <!-- Progress hero -->
            <div class="bezel animate-rise lg:col-span-8">
                <div class="bezel-core relative flex h-full flex-col justify-between gap-10 overflow-hidden p-7">
                    <div class="flex items-start justify-between gap-4">
                        <div>
                            <p class="tabular font-mono text-[13px] text-surface-500">Run #{{ search.id }}</p>
                            <h1 class="mt-1 text-2xl font-semibold capitalize tracking-tight">{{ search.type }} run</h1>
                        </div>
                        <div class="flex items-center gap-3">
                            <span v-if="connected" class="flex items-center gap-1.5 text-xs text-primary-600 dark:text-primary-300" aria-live="polite">
                                <PhBroadcast :size="15" weight="light" /> Live
                            </span>
                            <StatusTag :status="search.status" />
                        </div>
                    </div>

                    <div>
                        <p class="tabular font-mono text-[5.5rem] font-medium leading-none tracking-[-0.05em] sm:text-[7rem]" aria-live="polite">
                            {{ percent }}<span class="text-[0.4em] text-surface-400">%</span>
                        </p>
                        <p class="mt-3 text-sm text-surface-500">
                            <span class="tabular font-mono text-surface-700 dark:text-surface-200">{{ search.progress?.done ?? 0 }} / {{ search.progress?.total ?? 0 }}</span>
                            <span v-if="search.progress?.message"> · {{ search.progress.message }}</span>
                        </p>
                    </div>

                    <div class="h-1.5 w-full overflow-hidden rounded-full bg-black/5 dark:bg-white/[0.06]" role="progressbar" :aria-valuenow="percent" aria-valuemin="0" aria-valuemax="100" aria-label="Run progress">
                        <div
                            class="h-full rounded-full bg-gradient-to-r from-primary-600 to-primary-400 shadow-[0_0_16px_rgb(228_124_71/0.6)] transition-[width] duration-700 ease-[var(--ease-forge)]"
                            :style="{ width: percent + '%' }"
                        />
                    </div>

                    <p v-if="search.status === 'failed'" class="flex items-start gap-2 rounded-xl bg-red-500/10 px-3 py-2.5 text-sm text-red-700 dark:text-red-300" role="alert">
                        <PhWarningCircle :size="18" weight="light" class="mt-px shrink-0" /> {{ search.error || 'The run failed.' }}
                    </p>

                    <div class="pointer-events-none absolute -right-24 -top-24 h-64 w-64 rounded-full bg-primary-500/10 blur-3xl" aria-hidden="true" />
                </div>
            </div>

            <!-- Timeline -->
            <div class="bezel animate-rise lg:col-span-4 [animation-delay:100ms]">
                <div class="bezel-core h-full p-7">
                    <h2 class="flex items-center gap-2 text-[15px] font-semibold tracking-tight"><PhClock :size="17" weight="light" /> Timeline</h2>
                    <ol class="mt-6 space-y-5">
                        <li v-for="step in timeline" :key="step.label" class="flex gap-3" :class="!step.on && 'opacity-40'">
                            <span class="flex h-8 w-8 shrink-0 items-center justify-center rounded-[0.6rem]" :class="step.on ? 'bg-primary-500/15 text-primary-600 dark:text-primary-300' : 'bg-black/[0.04] dark:bg-white/[0.05]'">
                                <component :is="step.icon" :size="16" weight="light" />
                            </span>
                            <div>
                                <p class="text-sm font-medium">{{ step.label }}</p>
                                <p class="tabular font-mono text-xs text-surface-500">{{ time(step.at) }}</p>
                            </div>
                        </li>
                    </ol>
                    <dl class="mt-8 grid grid-cols-2 gap-4 border-t border-black/5 pt-6 text-sm dark:border-white/5">
                        <div>
                            <dt class="text-xs text-surface-500">Duration</dt>
                            <dd class="tabular mt-0.5 font-mono">{{ duration === null ? '—' : duration + 's' }}</dd>
                        </div>
                        <div>
                            <dt class="text-xs text-surface-500">Steps</dt>
                            <dd class="tabular mt-0.5 font-mono">{{ search.params?.steps }} × {{ search.params?.step_seconds }}s</dd>
                        </div>
                    </dl>
                </div>
            </div>
        </div>
    </section>
</template>
