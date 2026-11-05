import axios from 'axios';

/** Single HTTP layer for the SPA: Sanctum cookie auth + one place for 401/419 handling. */
export const http = axios.create({
    baseURL: '/api/v1',
    withCredentials: true,
    withXSRFToken: true,
    headers: { Accept: 'application/json', 'X-Requested-With': 'XMLHttpRequest' },
});

let onUnauthenticated = () => {};

export function setUnauthenticatedHandler(fn) {
    onUnauthenticated = fn;
}

http.interceptors.response.use(
    (res) => res,
    (error) => {
        const status = error.response?.status;
        if (status === 401 || status === 419) {
            onUnauthenticated();
        }
        return Promise.reject(error);
    },
);

export function csrfCookie() {
    return axios.get('/sanctum/csrf-cookie', { withCredentials: true });
}

/** Laravel 422 → { field: 'first message' } */
export function fieldErrors(error) {
    const errors = error.response?.status === 422 ? error.response.data.errors ?? {} : {};
    return Object.fromEntries(Object.entries(errors).map(([k, v]) => [k, v[0]]));
}
