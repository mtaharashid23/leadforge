/* LeadForge service worker (spec §28).
 * - Precaches the app shell (built JS/CSS/fonts/icons) so the UI opens instantly and offline.
 * - API and Sanctum are NEVER cached: leads are live, auth-protected data.
 * - Page navigations go to the network; offline they get /offline.html.
 * - New versions wait until the user accepts the "update available" prompt.
 */
import { cleanupOutdatedCaches, matchPrecache, precacheAndRoute } from 'workbox-precaching';
import { NavigationRoute, registerRoute, setCatchHandler } from 'workbox-routing';
import { NetworkOnly } from 'workbox-strategies';

precacheAndRoute(self.__WB_MANIFEST);
cleanupOutdatedCaches();

const isPrivate = (url) => url.pathname.startsWith('/api/') || url.pathname.startsWith('/sanctum/');

registerRoute(({ url }) => isPrivate(url), new NetworkOnly());
registerRoute(new NavigationRoute(new NetworkOnly(), { denylist: [/^\/api\//, /^\/sanctum\//] }));

setCatchHandler(async ({ request }) => {
    if (request.mode === 'navigate') {
        return (await matchPrecache('/offline.html')) ?? Response.error();
    }
    return Response.error();
});

self.addEventListener('message', (event) => {
    if (event.data?.type === 'SKIP_WAITING') self.skipWaiting();
});
