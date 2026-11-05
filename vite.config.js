import { defineConfig } from 'vite';
import laravel from 'laravel-vite-plugin';
import vue from '@vitejs/plugin-vue';
import tailwindcss from '@tailwindcss/vite';
import { VitePWA } from 'vite-plugin-pwa';

export default defineConfig({
    plugins: [
        laravel({
            input: ['resources/css/app.css', 'resources/js/app.js'],
            refresh: true,
        }),
        vue({
            template: { transformAssetUrls: { base: null, includeAbsolute: false } },
        }),
        tailwindcss(),
        // PWA (spec §28). Laravel builds into public/build, but the service worker and manifest
        // must live at the site root to control every page, so they are written to public/.
        VitePWA({
            strategies: 'injectManifest',
            srcDir: 'resources/js',
            filename: 'sw.js',
            outDir: 'public',
            base: '/',
            scope: '/',
            registerType: 'prompt',
            injectRegister: false,
            manifestFilename: 'manifest.webmanifest',
            injectManifest: {
                globDirectory: 'public',
                globPatterns: ['build/assets/*.{js,css,woff2}', 'offline.html', 'favicon.svg', 'icons/*.png'],
                maximumFileSizeToCacheInBytes: 3 * 1024 * 1024,
            },
            manifest: {
                id: '/',
                name: 'LeadForge',
                short_name: 'LeadForge',
                description: 'Find, verify and score business leads from public sources.',
                start_url: '/',
                scope: '/',
                display: 'standalone',
                orientation: 'any',
                background_color: '#0a0a0d',
                theme_color: '#0a0a0d',
                categories: ['business', 'productivity'],
                icons: [
                    { src: '/icons/pwa-64x64.png', sizes: '64x64', type: 'image/png' },
                    { src: '/icons/pwa-192x192.png', sizes: '192x192', type: 'image/png' },
                    { src: '/icons/pwa-512x512.png', sizes: '512x512', type: 'image/png' },
                    { src: '/icons/maskable-icon-512x512.png', sizes: '512x512', type: 'image/png', purpose: 'maskable' },
                ],
            },
            devOptions: { enabled: false },
        }),
    ],
    server: {
        watch: {
            ignored: ['**/storage/framework/views/**', '**/workers/**', '**/docs/**'],
        },
    },
});
