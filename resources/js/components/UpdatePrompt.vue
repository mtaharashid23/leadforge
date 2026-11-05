<script setup>
import { PhArrowsClockwise, PhX } from '@phosphor-icons/vue';
import { useRegisterSW } from 'virtual:pwa-register/vue';

// A new version waits until the user accepts, so nothing reloads under an unsaved form.
const { needRefresh, updateServiceWorker } = useRegisterSW({
    onRegisterError(error) {
        console.warn('[pwa] service worker registration failed', error);
    },
});
</script>

<template>
    <Transition
        enter-active-class="transition duration-500 ease-[var(--ease-expo)]"
        enter-from-class="translate-y-6 opacity-0"
        leave-active-class="transition duration-300 ease-[var(--ease-forge)]"
        leave-to-class="translate-y-6 opacity-0"
    >
        <div v-if="needRefresh" class="fixed inset-x-4 bottom-[max(1rem,env(safe-area-inset-bottom))] z-50 mx-auto max-w-md" role="status" aria-live="polite">
            <div class="glass flex items-center gap-3 rounded-full py-1.5 pl-5 pr-1.5 shadow-[0_12px_40px_-12px_rgb(0_0_0/0.5)]">
                <p class="flex-1 text-sm">A new version of LeadForge is ready.</p>
                <button type="button" class="pill-btn !py-1 !pl-4" @click="updateServiceWorker(true)">
                    Reload <span class="pill-btn-icon !h-7 !w-7"><PhArrowsClockwise :size="14" weight="bold" /></span>
                </button>
                <button type="button" class="ghost-btn w-9 justify-center px-0" aria-label="Dismiss" @click="needRefresh = false"><PhX :size="16" weight="light" /></button>
            </div>
        </div>
    </Transition>
</template>
