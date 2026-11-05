import { ref } from 'vue';

const dark = ref(document.documentElement.classList.contains('app-dark'));

/** Dark-first theme switch, remembered per browser (a convenience only). */
export function useTheme() {
    function toggle() {
        dark.value = !dark.value;
        document.documentElement.classList.toggle('app-dark', dark.value);
        try {
            localStorage.setItem('lf-theme', dark.value ? 'dark' : 'light');
        } catch {
            /* storage unavailable: theme just won't persist */
        }
    }
    return { dark, toggle };
}
