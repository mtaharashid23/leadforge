import { onBeforeUnmount, ref, watch } from 'vue';
import { http } from '../api/http';

const TERMINAL = ['done', 'failed', 'cancelled'];

/**
 * Live view of one search: load the snapshot, then follow the SSE stream.
 * The server closes each stream after ~25 s and EventSource reconnects by itself (retry: 2000);
 * every connection starts with the latest persisted snapshot. If the stream dies for good
 * (401/403/404/500 — EventSource won't retry those), we re-fetch over HTTP so the real state
 * shows and the shared 401 handler can redirect to login.
 */
export function useLiveSearch(idRef) {
    const search = ref(null);
    const error = ref(null);
    const connected = ref(false);
    let source = null;
    let currentId = null;

    function close() {
        source?.close();
        source = null;
        connected.value = false;
    }

    async function fetchSnapshot(id) {
        const { data } = await http.get(`/searches/${id}`);
        if (id !== currentId) return null; // a newer id was requested meanwhile
        search.value = data.data;
        return data.data;
    }

    function follow(id) {
        close();
        source = new EventSource(`/api/v1/searches/${id}/stream`, { withCredentials: true });
        source.onopen = () => (connected.value = true);
        source.addEventListener('progress', (e) => {
            if (id !== currentId) return;
            search.value = JSON.parse(e.data);
            if (TERMINAL.includes(search.value.status)) close();
        });
        source.addEventListener('gone', () => {
            close();
            error.value = 'This search no longer exists.';
        });
        source.onerror = async () => {
            connected.value = false;
            if (source?.readyState !== EventSource.CLOSED || id !== currentId) return; // still retrying
            close();
            try {
                const s = await fetchSnapshot(id);
                if (s && !TERMINAL.includes(s.status)) setTimeout(() => id === currentId && follow(id), 5000);
            } catch (e) {
                error.value = e.response?.status === 404 ? 'This search no longer exists.' : 'Lost connection to the server.';
            }
        };
    }

    async function load(id) {
        currentId = id;
        close();
        error.value = null;
        search.value = null;
        try {
            const s = await fetchSnapshot(id);
            if (s && !TERMINAL.includes(s.status)) follow(id);
        } catch (e) {
            if (id === currentId) error.value = e.response?.status === 404 ? 'Search not found.' : 'Could not load this search.';
        }
    }

    watch(idRef, (id) => id && load(id), { immediate: true });
    onBeforeUnmount(() => {
        currentId = null;
        close();
    });

    return { search, error, connected };
}
