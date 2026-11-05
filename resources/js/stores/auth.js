import { defineStore } from 'pinia';
import { computed, ref } from 'vue';
import { csrfCookie, http } from '../api/http';

export const useAuthStore = defineStore('auth', () => {
    const user = ref(null);
    const loaded = ref(false);

    const isLoggedIn = computed(() => user.value !== null);
    const can = (permission) => user.value?.permissions?.includes(permission) ?? false;

    async function fetchMe() {
        try {
            const { data } = await http.get('/auth/me');
            user.value = data.data;
        } catch {
            user.value = null;
        } finally {
            loaded.value = true;
        }
    }

    async function login(email, password) {
        await csrfCookie();
        const { data } = await http.post('/auth/login', { email, password });
        user.value = data.data;
        loaded.value = true;
    }

    async function logout() {
        try {
            await http.post('/auth/logout');
        } finally {
            reset();
        }
    }

    function reset() {
        user.value = null;
    }

    return { user, loaded, isLoggedIn, can, fetchMe, login, logout, reset };
});
