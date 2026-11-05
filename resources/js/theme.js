import { definePreset } from '@primeuix/themes';
import Aura from '@primeuix/themes/aura';

/**
 * "Forge" theme: ink-charcoal surfaces + a single ember accent (desaturated, <80% saturation).
 * Dark-first; the light scheme shares the same hues.
 */
const ember = {
    50: '#fdf4ee',
    100: '#fae5d6',
    200: '#f4c7a9',
    300: '#eca275',
    400: '#e47c47',
    500: '#d9622c',
    600: '#bf4e21',
    700: '#9d3e1d',
    800: '#7e341d',
    900: '#672d1b',
    950: '#38150b',
};

const ink = {
    0: '#ffffff',
    50: '#f6f6f7',
    100: '#ececee',
    200: '#d6d6da',
    300: '#b4b4bb',
    400: '#8b8b94',
    500: '#6c6c75',
    600: '#55555d',
    700: '#3f3f45',
    800: '#26262b',
    900: '#17171b',
    950: '#0c0c0f',
};

export const ForgePreset = definePreset(Aura, {
    semantic: {
        primary: ember,
        focusRing: { width: '2px', style: 'solid', color: '{primary.400}', offset: '2px' },
        formField: { borderRadius: '0.75rem' },
        colorScheme: {
            light: {
                surface: ink,
                primary: { color: '{primary.600}', contrastColor: '#ffffff', hoverColor: '{primary.700}', activeColor: '{primary.800}' },
            },
            dark: {
                surface: ink,
                primary: { color: '{primary.400}', contrastColor: '{surface.950}', hoverColor: '{primary.300}', activeColor: '{primary.200}' },
                formField: { background: 'rgba(255,255,255,0.03)', borderColor: 'rgba(255,255,255,0.10)', hoverBorderColor: 'rgba(255,255,255,0.20)' },
            },
        },
    },
});
