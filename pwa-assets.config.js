import { defineConfig, minimal2023Preset } from '@vite-pwa/assets-generator/config';

// Generates PWA icons from the LeadForge mark: `npx pwa-assets-generator`
export default defineConfig({
    headLinkOptions: { preset: '2023' },
    preset: {
        ...minimal2023Preset,
        transparent: { ...minimal2023Preset.transparent, favicons: [] },
        maskable: { ...minimal2023Preset.maskable, padding: 0.25, resizeOptions: { background: '#0a0a0d' } },
        apple: { ...minimal2023Preset.apple, padding: 0.2, resizeOptions: { background: '#0a0a0d' } },
    },
    images: ['public/icons/icon-source.svg'],
});
