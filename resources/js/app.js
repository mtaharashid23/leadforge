import { createApp } from 'vue';
import { createPinia } from 'pinia';
import PrimeVue from 'primevue/config';
import ToastService from 'primevue/toastservice';
import { ForgePreset } from './theme';
import App from './App.vue';
import { router } from './router';
import { setUnauthenticatedHandler } from './api/http';
import { useAuthStore } from './stores/auth';

const app = createApp(App);
const pinia = createPinia();

app.use(pinia);
app.use(router);
// PrimeVue 5 needs a PrimeUI license key (VITE_PRIMEUI_LICENSE in .env, never committed).
app.use(PrimeVue, {
    license: import.meta.env.VITE_PRIMEUI_LICENSE || null,
    theme: { preset: ForgePreset, options: { darkModeSelector: '.app-dark' } },
});
app.use(ToastService);

setUnauthenticatedHandler(() => {
    useAuthStore(pinia).reset();
    if (router.currentRoute.value.name !== 'login') {
        router.push({ name: 'login' });
    }
});

app.mount('#app');
