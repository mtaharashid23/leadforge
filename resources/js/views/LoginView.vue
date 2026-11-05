<script setup>
import { PhArrowRight, PhEnvelopeSimple, PhLockSimple, PhWarningCircle } from '@phosphor-icons/vue';
import InputText from 'primevue/inputtext';
import Password from 'primevue/password';
import { reactive, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { fieldErrors } from '../api/http';
import BrandMark from '../components/BrandMark.vue';
import { useAuthStore } from '../stores/auth';

const auth = useAuthStore();
const router = useRouter();
const route = useRoute();

const form = reactive({ email: '', password: '' });
const errors = ref({});
const failure = ref('');
const submitting = ref(false);

async function submit() {
    submitting.value = true;
    errors.value = {};
    failure.value = '';
    try {
        await auth.login(form.email, form.password);
        router.push(typeof route.query.redirect === 'string' ? route.query.redirect : { name: 'searches' });
    } catch (e) {
        errors.value = fieldErrors(e);
        if (!Object.keys(errors.value).length) {
            failure.value = e.response?.status === 429 ? 'Too many attempts. Wait a minute and try again.' : 'Could not reach the server. Try again in a moment.';
        }
    } finally {
        submitting.value = false;
    }
}

const sources = ['Google Maps', 'OpenStreetMap', 'Foursquare', 'Company sites', 'Registries', 'Meta Ad Library'];
</script>

<template>
    <div class="relative grid min-h-[100dvh] overflow-hidden lg:grid-cols-[1.15fr_1fr]">
        <!-- Brand panel -->
        <section class="relative hidden flex-col justify-between p-12 lg:flex" aria-hidden="true">
            <div class="flex items-center gap-2.5 animate-rise">
                <BrandMark :size="34" />
                <span class="text-lg font-semibold tracking-tight">LeadForge</span>
            </div>

            <div class="max-w-xl">
                <span class="eyebrow animate-rise [animation-delay:80ms]">Lead engine · self-hosted</span>
                <h1 class="mt-6 text-6xl font-semibold leading-[0.95] tracking-[-0.035em] text-balance animate-rise [animation-delay:160ms] xl:text-7xl">
                    Every business,<br />
                    <span class="text-primary-500 dark:text-primary-400">one record.</span>
                </h1>
                <p class="mt-6 max-w-md text-[15px] leading-relaxed text-surface-500 animate-rise [animation-delay:260ms]">
                    Pick a niche and a city. LeadForge searches public sources, merges duplicates, checks contacts and ranks who to call first.
                </p>
            </div>

            <ul class="flex flex-wrap gap-2 animate-rise [animation-delay:360ms]">
                <li v-for="s in sources" :key="s" class="rounded-full px-3 py-1 text-xs text-surface-500 ring-1 ring-black/10 dark:ring-white/10">{{ s }}</li>
            </ul>

            <!-- ember core -->
            <div class="pointer-events-none absolute left-[45%] top-1/3 h-[34rem] w-[34rem] -translate-x-1/2 rounded-full bg-primary-500/15 blur-[140px]" />
        </section>

        <!-- Form -->
        <section class="flex items-center justify-center px-4 py-12">
            <div class="bezel w-full max-w-[25rem] animate-rise [animation-delay:120ms]">
                <form class="bezel-core space-y-6 p-8" novalidate @submit.prevent="submit">
                    <div>
                        <div class="mb-6 flex items-center gap-2.5 lg:hidden">
                            <BrandMark :size="30" />
                            <span class="font-semibold tracking-tight">LeadForge</span>
                        </div>
                        <h2 class="text-2xl font-semibold tracking-tight">Sign in</h2>
                        <p class="mt-1 text-sm text-surface-500">Use your workspace account.</p>
                    </div>

                    <p v-if="failure" class="flex items-start gap-2 rounded-xl bg-red-500/10 px-3 py-2.5 text-sm text-red-700 dark:text-red-300" role="alert">
                        <PhWarningCircle :size="18" weight="light" class="mt-px shrink-0" /> {{ failure }}
                    </p>

                    <div class="space-y-1.5">
                        <label for="email" class="text-[13px] font-medium">Email</label>
                        <div class="relative">
                            <PhEnvelopeSimple :size="17" weight="light" class="pointer-events-none absolute left-3 top-1/2 z-10 -translate-y-1/2 text-surface-400" />
                            <InputText id="email" v-model="form.email" type="email" autocomplete="username" class="w-full !pl-9" :invalid="!!errors.email" :aria-describedby="errors.email ? 'email-error' : undefined" autofocus />
                        </div>
                        <p v-if="errors.email" id="email-error" class="text-xs text-red-600 dark:text-red-400">{{ errors.email }}</p>
                    </div>

                    <div class="space-y-1.5">
                        <label for="password" class="text-[13px] font-medium">Password</label>
                        <div class="relative">
                            <PhLockSimple :size="17" weight="light" class="pointer-events-none absolute left-3 top-1/2 z-10 -translate-y-1/2 text-surface-400" />
                            <Password v-model="form.password" input-id="password" :feedback="false" toggle-mask autocomplete="current-password" class="w-full" input-class="w-full !pl-9" :invalid="!!errors.password" />
                        </div>
                        <p v-if="errors.password" class="text-xs text-red-600 dark:text-red-400">{{ errors.password }}</p>
                    </div>

                    <button type="submit" class="pill-btn w-full justify-between" :disabled="submitting">
                        <span>{{ submitting ? 'Signing in…' : 'Sign in' }}</span>
                        <span class="pill-btn-icon"><PhArrowRight :size="16" weight="bold" /></span>
                    </button>
                </form>
            </div>
        </section>
    </div>
</template>
