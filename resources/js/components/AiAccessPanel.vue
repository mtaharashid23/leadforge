<script setup>
import { PhCheck, PhCopy, PhKey, PhPlus, PhRobot, PhTrash, PhWarningCircle } from '@phosphor-icons/vue';
import Dialog from 'primevue/dialog';
import { useToast } from 'primevue/usetoast';
import { computed, nextTick, reactive, ref } from 'vue';
import { fieldErrors, http } from '../api/http';

/**
 * MCP access (Phase 4 Task 8): tokens that let an AI assistant (Claude Desktop, Claude Code…) read this
 * workspace's searches and leads, and optionally start searches. A token is shown once, then only its name.
 */
const toast = useToast();
const tokens = ref([]);
const meta = ref({ endpoint: '', can_write: false });
const loading = ref(true);
const loadError = ref(false);

async function load() {
    try {
        const { data } = await http.get('/mcp/tokens');
        tokens.value = data.data;
        meta.value = data.meta;
        loadError.value = false;
    } catch {
        loadError.value = true;
    } finally {
        loading.value = false;
    }
}
load();

const creating = ref(false);
const form = reactive({ name: 'Claude', write: false });
const errors = ref({});
const saving = ref(false);
const created = ref(null); // { name, plain_text, access } shown once
const tab = ref('code');

function openNew() {
    Object.assign(form, { name: 'Claude', write: false });
    errors.value = {};
    created.value = null;
    tab.value = 'code';
    creating.value = true;
}

async function create() {
    saving.value = true;
    errors.value = {};
    try {
        const { data } = await http.post('/mcp/tokens', { name: form.name, write: form.write });
        created.value = data.data;
        load();
    } catch (e) {
        errors.value = fieldErrors(e);
        await nextTick();
        document.querySelector('.p-dialog [aria-invalid="true"]')?.focus();
        if (!Object.keys(errors.value).length) toast.add({ severity: 'error', summary: 'Token not created', detail: 'Try again.', life: 3500 });
    } finally {
        saving.value = false;
    }
}

const snippet = computed(() => {
    if (!created.value) return '';
    const url = meta.value.endpoint;
    const token = created.value.plain_text;
    if (tab.value === 'code') {
        return `claude mcp add --transport http leadforge ${url} --header "Authorization: Bearer ${token}"`;
    }
    return JSON.stringify({
        mcpServers: {
            leadforge: { command: 'npx', args: ['-y', 'mcp-remote', url, '--header', `Authorization: Bearer ${token}`] },
        },
    }, null, 2);
});

const copied = ref('');
async function copy(text, what) {
    try {
        await navigator.clipboard.writeText(text);
        copied.value = what;
        setTimeout(() => copied.value === what && (copied.value = ''), 1500);
    } catch {
        toast.add({ severity: 'error', summary: 'Copy failed', detail: 'Your browser blocked clipboard access. Select the text and copy it.', life: 4000 });
    }
}

const confirmRevoke = ref(null);
const revoking = ref(false);
async function revoke() {
    revoking.value = true;
    try {
        await http.delete(`/mcp/tokens/${confirmRevoke.value.id}`);
        toast.add({ severity: 'success', summary: 'Token revoked', detail: 'Assistants using it lose access at once.', life: 3000 });
        confirmRevoke.value = null;
        load();
    } catch {
        toast.add({ severity: 'error', summary: 'Not revoked', detail: 'Try again.', life: 3500 });
    } finally {
        revoking.value = false;
    }
}

const when = (iso) => (iso ? new Date(iso).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : 'never');
</script>

<template>
    <section class="space-y-4" aria-labelledby="ai-access-title">
        <div class="flex flex-wrap items-end justify-between gap-4">
            <div>
                <h2 id="ai-access-title" class="flex items-center gap-2 text-xl font-semibold tracking-tight"><PhRobot :size="22" weight="light" class="text-surface-400" /> AI assistants</h2>
                <p class="mt-1.5 max-w-xl text-sm text-surface-500">
                    Ask Claude about your leads: “best dentists in Gulberg with a verified email”, “who is hiring?”. A token works in this workspace only, with your role, and never on anything else.
                </p>
            </div>
            <button type="button" class="pill-btn" @click="openNew"><PhPlus :size="16" weight="light" /> Create token</button>
        </div>

        <div v-if="loading" class="h-20 animate-pulse rounded-3xl bg-black/5 dark:bg-white/5" aria-busy="true" />
        <p v-else-if="loadError" class="rounded-2xl bg-red-500/10 px-4 py-3 text-sm text-red-700 dark:text-red-300" role="alert">Could not load your tokens. Reload the page to try again.</p>
        <div v-else-if="!tokens.length" class="rounded-3xl bg-black/[0.03] px-5 py-6 text-sm text-surface-500 dark:bg-white/[0.03]">
            No tokens yet. Create one, paste the setup line into Claude Code or Claude Desktop, and ask away.
        </div>
        <ul v-else class="divide-y divide-black/5 rounded-3xl ring-1 ring-black/5 dark:divide-white/5 dark:ring-white/[0.07]">
            <li v-for="t in tokens" :key="t.id" class="flex items-center gap-3 px-5 py-3.5">
                <span class="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-primary-500/10 text-primary-600 dark:text-primary-300"><PhKey :size="17" weight="light" /></span>
                <div class="min-w-0 flex-1">
                    <p class="truncate text-sm font-medium">{{ t.name }}</p>
                    <p class="text-xs text-surface-500">
                        {{ t.access === 'read_write' ? 'Reads leads, starts searches' : 'Reads leads' }} · last used {{ when(t.last_used_at) }} · created {{ when(t.created_at) }}
                    </p>
                </div>
                <button type="button" class="ghost-btn h-9 w-9 shrink-0 justify-center px-0 hover:!text-red-600" :aria-label="`Revoke ${t.name}`" @click="confirmRevoke = t"><PhTrash :size="16" weight="light" /></button>
            </li>
        </ul>

        <Dialog :visible="creating" modal :draggable="false" :header="created ? 'Connect your assistant' : 'Create an AI token'" class="w-[min(38rem,calc(100vw-2rem))]" @update:visible="(v) => (creating = v)">
            <form v-if="!created" id="ai-token-form" class="space-y-4" novalidate @submit.prevent="create">
                <div class="space-y-1.5">
                    <label for="ai-name" class="text-[13px] font-medium">Name</label>
                    <input id="ai-name" v-model="form.name" class="lf-input w-full" maxlength="60" autofocus placeholder="Claude Desktop on my laptop"
                           :aria-invalid="!!errors.name || undefined" aria-describedby="ai-name-err" />
                    <p v-if="errors.name" id="ai-name-err" class="text-xs text-red-600 dark:text-red-400">{{ errors.name }}</p>
                </div>
                <fieldset class="space-y-2">
                    <legend class="text-[13px] font-medium">What may it do?</legend>
                    <label class="flex cursor-pointer items-start gap-3 rounded-2xl p-3 ring-1 ring-black/5 has-[:checked]:ring-primary-500/60 dark:ring-white/10">
                        <input v-model="form.write" type="radio" :value="false" class="mt-1 accent-primary-600" />
                        <span><span class="block text-sm font-medium">Read leads</span><span class="block text-xs text-surface-500">Searches, leads, pipeline. Nothing is changed.</span></span>
                    </label>
                    <label class="flex items-start gap-3 rounded-2xl p-3 ring-1 ring-black/5 has-[:checked]:ring-primary-500/60 dark:ring-white/10" :class="meta.can_write ? 'cursor-pointer' : 'cursor-not-allowed opacity-60'">
                        <input v-model="form.write" type="radio" :value="true" :disabled="!meta.can_write" class="mt-1 accent-primary-600" aria-describedby="ai-write-hint" />
                        <span><span class="block text-sm font-medium">Read leads and start searches</span>
                            <span id="ai-write-hint" class="block text-xs text-surface-500">{{ meta.can_write ? 'Up to 10 searches an hour.' : 'Your role cannot start searches.' }}</span></span>
                    </label>
                    <p v-if="errors.write" class="text-xs text-red-600 dark:text-red-400">{{ errors.write }}</p>
                </fieldset>
            </form>

            <div v-else class="space-y-4">
                <p class="flex items-start gap-2 rounded-2xl bg-amber-500/10 px-3 py-2.5 text-sm text-amber-800 dark:text-amber-200" role="note">
                    <PhWarningCircle :size="17" weight="light" class="mt-px shrink-0" /> Copy it now: this token is shown once. Treat it like a password.
                </p>
                <div class="flex items-center gap-2 rounded-2xl bg-black/[0.04] p-2 pl-3 dark:bg-white/[0.05]">
                    <code class="min-w-0 flex-1 truncate font-mono text-xs" :title="created.plain_text">{{ created.plain_text }}</code>
                    <button type="button" class="ghost-btn !h-8 shrink-0 text-xs" @click="copy(created.plain_text, 'token')">
                        <component :is="copied === 'token' ? PhCheck : PhCopy" :size="14" weight="light" /> {{ copied === 'token' ? 'Copied' : 'Copy' }}
                    </button>
                </div>
                <div class="space-y-2">
                    <div class="flex gap-2" role="tablist" aria-label="Assistant">
                        <button type="button" role="tab" class="chip-toggle" :aria-selected="tab === 'code'" :aria-pressed="tab === 'code'" @click="tab = 'code'">Claude Code</button>
                        <button type="button" role="tab" class="chip-toggle" :aria-selected="tab === 'desktop'" :aria-pressed="tab === 'desktop'" @click="tab = 'desktop'">Claude Desktop</button>
                    </div>
                    <p class="text-xs text-surface-500">
                        <template v-if="tab === 'code'">Run this once in a terminal, then ask Claude Code about your leads.</template>
                        <template v-else>Settings → Developer → Edit config, add this to claude_desktop_config.json (needs Node.js), then restart Claude Desktop.</template>
                    </p>
                    <div class="relative">
                        <pre class="max-h-56 overflow-auto whitespace-pre-wrap break-all rounded-2xl bg-black/[0.04] p-3 pr-20 font-mono text-[11px] leading-relaxed dark:bg-white/[0.05]">{{ snippet }}</pre>
                        <button type="button" class="ghost-btn absolute right-2 top-2 !h-8 text-xs" @click="copy(snippet, 'snippet')">
                            <component :is="copied === 'snippet' ? PhCheck : PhCopy" :size="14" weight="light" /> {{ copied === 'snippet' ? 'Copied' : 'Copy' }}
                        </button>
                    </div>
                    <p class="text-xs text-surface-500">Endpoint: <span class="font-mono [overflow-wrap:anywhere]">{{ meta.endpoint }}</span></p>
                </div>
            </div>

            <template #footer>
                <template v-if="!created">
                    <button type="button" class="ghost-btn !h-10 px-4" @click="creating = false">Cancel</button>
                    <button type="submit" form="ai-token-form" class="pill-btn" :disabled="saving">{{ saving ? 'Creating…' : 'Create token' }}</button>
                </template>
                <button v-else type="button" class="pill-btn" @click="creating = false">Done</button>
            </template>
        </Dialog>

        <Dialog :visible="!!confirmRevoke" modal :draggable="false" header="Revoke this token?" class="w-[min(28rem,calc(100vw-2rem))]" @update:visible="(v) => !v && (confirmRevoke = null)">
            <p class="text-sm text-surface-600 dark:text-surface-300">Assistants using “{{ confirmRevoke?.name }}” lose access at once. This cannot be undone.</p>
            <template #footer>
                <button type="button" class="ghost-btn !h-10 px-4" autofocus @click="confirmRevoke = null">Keep it</button>
                <button type="button" class="pill-btn !bg-red-600 hover:!bg-red-700" :disabled="revoking" @click="revoke">{{ revoking ? 'Revoking…' : 'Revoke' }}</button>
            </template>
        </Dialog>
    </section>
</template>
