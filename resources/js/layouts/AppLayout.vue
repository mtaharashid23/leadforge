<script setup>
import { PhKanban, PhMagnifyingGlass, PhMoon, PhPlugsConnected, PhSignOut, PhSquaresFour, PhSun, PhTarget } from '@phosphor-icons/vue';
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import BrandMark from '../components/BrandMark.vue';
import NotificationBell from '../components/NotificationBell.vue';
import { useTheme } from '../composables/useTheme';
import { useAuthStore } from '../stores/auth';

const auth = useAuthStore();
const router = useRouter();
const { dark, toggle } = useTheme();

const initials = computed(() =>
    (auth.user?.name ?? '?')
        .split(/\s+/)
        .map((p) => p[0])
        .join('')
        .slice(0, 2)
        .toUpperCase(),
);

const tabs = computed(() => [
    { name: 'searches', label: 'Overview', icon: PhSquaresFour, exact: true },
    ...(auth.can('searches.run') ? [{ name: 'search-new', label: 'Search', icon: PhMagnifyingGlass }] : []),
    { name: 'pipeline', label: 'Pipeline', icon: PhKanban },
    { name: 'profiles', label: 'Profiles', icon: PhTarget },
    ...(auth.can('exports.run') ? [{ name: 'integrations', label: 'Send', icon: PhPlugsConnected }] : []),
]);

async function logout() {
    await auth.logout();
    router.push({ name: 'login' });
}
</script>

<template>
    <div class="min-h-[100dvh] pb-28 sm:pb-16">
        <!-- Floating island nav -->
        <header class="sticky top-4 z-40 px-4">
            <nav class="glass mx-auto flex max-w-6xl items-center justify-between rounded-full py-1.5 pl-2 pr-1.5" aria-label="Main">
                <div class="flex items-center gap-6">
                    <RouterLink :to="{ name: 'searches' }" class="flex items-center gap-2.5 rounded-full py-1 pl-1 pr-3">
                        <BrandMark :size="30" />
                        <span class="text-[15px] font-semibold tracking-tight">LeadForge</span>
                    </RouterLink>
                    <div class="hidden items-center gap-1 sm:flex">
                        <RouterLink :to="{ name: 'searches' }" class="ghost-btn" exact-active-class="!bg-primary-500/10 !text-primary-700 dark:!text-primary-300" aria-label="Overview">
                            <PhSquaresFour :size="17" weight="light" /> <span class="hidden lg:inline">Overview</span>
                        </RouterLink>
                        <RouterLink v-if="auth.can('searches.run')" :to="{ name: 'search-new' }" class="ghost-btn" active-class="!bg-primary-500/10 !text-primary-700 dark:!text-primary-300" aria-label="New search">
                            <PhMagnifyingGlass :size="17" weight="light" /> <span class="hidden lg:inline">New search</span>
                        </RouterLink>
                        <RouterLink :to="{ name: 'pipeline' }" class="ghost-btn" active-class="!bg-primary-500/10 !text-primary-700 dark:!text-primary-300" aria-label="Pipeline">
                            <PhKanban :size="17" weight="light" /> <span class="hidden lg:inline">Pipeline</span>
                        </RouterLink>
                        <RouterLink :to="{ name: 'profiles' }" class="ghost-btn" active-class="!bg-primary-500/10 !text-primary-700 dark:!text-primary-300" aria-label="Profiles">
                            <PhTarget :size="17" weight="light" /> <span class="hidden lg:inline">Profiles</span>
                        </RouterLink>
                        <RouterLink v-if="auth.can('exports.run')" :to="{ name: 'integrations' }" class="ghost-btn" active-class="!bg-primary-500/10 !text-primary-700 dark:!text-primary-300" aria-label="Integrations">
                            <PhPlugsConnected :size="17" weight="light" /> <span class="hidden lg:inline">Integrations</span>
                        </RouterLink>
                    </div>
                </div>
                <div class="flex items-center gap-1">
                    <NotificationBell />
                    <button type="button" class="ghost-btn w-9 justify-center px-0" :aria-label="dark ? 'Switch to light theme' : 'Switch to dark theme'" @click="toggle">
                        <component :is="dark ? PhSun : PhMoon" :size="18" weight="light" />
                    </button>
                    <div class="mx-1 hidden items-center gap-2.5 sm:flex">
                        <span class="flex h-8 w-8 items-center justify-center rounded-[0.65rem] bg-primary-500/15 text-xs font-semibold text-primary-700 dark:text-primary-300" aria-hidden="true">{{ initials }}</span>
                        <div class="leading-tight">
                            <p class="text-[13px] font-medium">{{ auth.user?.name }}</p>
                            <p class="text-[11px] capitalize text-surface-500">{{ auth.user?.role }}</p>
                        </div>
                    </div>
                    <button type="button" class="ghost-btn w-9 justify-center px-0" aria-label="Log out" title="Log out" @click="logout">
                        <PhSignOut :size="18" weight="light" />
                    </button>
                </div>
            </nav>
        </header>

        <main id="main" class="mx-auto max-w-6xl px-4 pt-10">
            <RouterView />
        </main>

        <!-- Phone tab bar (the top links are hidden below sm) -->
        <nav class="glass fixed inset-x-3 bottom-3 z-40 rounded-3xl px-2 pb-[max(0.25rem,env(safe-area-inset-bottom))] pt-1 sm:hidden" aria-label="Main (mobile)">
            <ul class="flex justify-around">
                <li v-for="t in tabs" :key="t.name">
                    <RouterLink :to="{ name: t.name }" class="flex min-h-12 min-w-16 flex-col items-center justify-center gap-0.5 rounded-2xl px-2 text-[11px] text-surface-500"
                                :exact-active-class="t.exact ? '!text-primary-700 dark:!text-primary-300' : undefined"
                                :active-class="t.exact ? undefined : '!text-primary-700 dark:!text-primary-300'">
                        <component :is="t.icon" :size="20" weight="light" /> {{ t.label }}
                    </RouterLink>
                </li>
            </ul>
        </nav>
    </div>
</template>
