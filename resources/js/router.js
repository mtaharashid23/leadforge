import { createRouter, createWebHistory } from 'vue-router';
import { useAuthStore } from './stores/auth';

const routes = [
    { path: '/login', name: 'login', component: () => import('./views/LoginView.vue'), meta: { guest: true } },
    {
        path: '/',
        component: () => import('./layouts/AppLayout.vue'),
        children: [
            { path: '', redirect: { name: 'searches' } },
            { path: 'searches', name: 'searches', component: () => import('./views/SearchesView.vue') },
            { path: 'searches/new', name: 'search-new', component: () => import('./views/NewSearchView.vue'), meta: { permission: 'searches.run' } },
            { path: 'profiles', name: 'profiles', component: () => import('./views/ProfilesView.vue') },
            { path: 'pipeline', name: 'pipeline', component: () => import('./views/PipelineView.vue') },
            { path: 'integrations', name: 'integrations', component: () => import('./views/IntegrationsView.vue'), meta: { permission: 'exports.run' } },
            { path: 'searches/:id(\\d+)', name: 'search', component: () => import('./views/SearchDetailView.vue'), props: (r) => ({ id: Number(r.params.id) }) },
        ],
    },
    { path: '/:pathMatch(.*)*', redirect: '/' },
];

export const router = createRouter({ history: createWebHistory(), routes });

router.beforeEach(async (to) => {
    const auth = useAuthStore();
    if (!auth.loaded) {
        await auth.fetchMe();
    }
    if (!to.meta.guest && !auth.isLoggedIn) {
        return { name: 'login', query: to.fullPath !== '/' ? { redirect: to.fullPath } : {} };
    }
    if (to.meta.guest && auth.isLoggedIn) {
        return { name: 'searches' };
    }
    if (to.meta.permission && !auth.can(to.meta.permission)) {
        return { name: 'searches' };
    }
});
