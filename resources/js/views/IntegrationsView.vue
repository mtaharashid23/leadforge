<script setup>
import { PhArrowLeft, PhPaperPlaneTilt, PhPlugsConnected, PhPlus, PhTrash } from '@phosphor-icons/vue';
import Dialog from 'primevue/dialog';
import { useToast } from 'primevue/usetoast';
import { computed, reactive, ref, nextTick } from 'vue';
import { fieldErrors, http } from '../api/http';
import { useAuthStore } from '../stores/auth';
import AiAccessPanel from '../components/AiAccessPanel.vue';

/** Where leads can be sent: your own webhook (n8n, Make, Zapier), Google Sheets, HubSpot, Pipedrive, Instantly. */
const auth = useAuthStore();
const toast = useToast();
const canManage = computed(() => auth.can('settings.manage'));
const KINDS = {
    webhook: { label: 'Webhook', hint: 'n8n, Make, Zapier, Pipedream or your own endpoint. JSON, signed with your secret.', fields: [['url', 'Endpoint URL (https)'], ['secret', 'Signing secret (optional)']] },
    sheets: { label: 'Google Sheets', hint: 'Deploy the Apps Script from docs/integrations/google-sheets.gs as a web app and paste its URL with ?key=…', fields: [['url', 'Web app URL with ?key=…']] },
    hubspot: { label: 'HubSpot', hint: 'Private app token with the companies write scope. Leads become companies.', fields: [['token', 'Private app token']] },
    pipedrive: { label: 'Pipedrive', hint: 'Personal API token. Leads become organizations with a contact person.', fields: [['token', 'API token']] },
    instantly: { label: 'Instantly', hint: 'API key (v2) and campaign ID. Only leads with a deliverable email are added.', fields: [['api_key', 'API key'], ['campaign_id', 'Campaign ID']] },
};
const rows = ref([]);
const loading = ref(true);
async function load() {
    try {
        rows.value = (await http.get('/integrations')).data.data;
    } finally {
        loading.value = false;
    }
}
load();

const editing = ref(false);
const form = reactive({ kind: 'webhook', name: '', config: {} });
const errors = ref({});
const saving = ref(false);
function openNew() {
    Object.assign(form, { kind: 'webhook', name: '', config: {} });
    errors.value = {};
    editing.value = true;
}
async function save() {
    saving.value = true;
    errors.value = {};
    try {
        await http.post('/integrations', { kind: form.kind, name: form.name || KINDS[form.kind].label, config: form.config });
        toast.add({ severity: 'success', summary: 'Integration added', detail: 'Use Test to send one sample lead.', life: 3000 });
        editing.value = false;
        load();
    } catch (e) {
        errors.value = fieldErrors(e);
        await nextTick();
        document.querySelector('.p-dialog [aria-invalid="true"]')?.focus();
        if (!Object.keys(errors.value).length) toast.add({ severity: 'error', summary: 'Not saved', detail: 'Try again.', life: 3500 });
    } finally {
        saving.value = false;
    }
}
const busy = ref({});
async function act(row, kind) {
    busy.value = { ...busy.value, [row.id]: kind };
    try {
        if (kind === 'test') {
            const { data } = await http.post(`/integrations/${row.id}/test`);
            toast.add({ severity: 'success', summary: 'Test sent', detail: data.data.message, life: 3500 });
        } else if (kind === 'toggle') {
            await http.patch(`/integrations/${row.id}`, { active: !row.active });
        } else {
            await http.delete(`/integrations/${row.id}`);
        }
        load();
    } catch (e) {
        toast.add({ severity: 'error', summary: kind === 'test' ? 'Test failed' : 'Action failed', detail: e.response?.data?.data?.message ?? 'Try again.', life: 5000 });
        load();
    } finally {
        const next = { ...busy.value };
        delete next[row.id];
        busy.value = next;
    }
}
const when = (iso) => (iso ? new Date(iso).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : 'never');
</script>

<template>
    <section class="space-y-8">
        <RouterLink :to="{ name: 'searches' }" class="ghost-btn -ml-3"><PhArrowLeft :size="16" weight="light" /> Overview</RouterLink>
        <div class="flex flex-wrap items-end justify-between gap-4">
            <div>
                <h1 class="flex items-center gap-2 text-3xl font-semibold tracking-tight"><PhPlugsConnected :size="28" weight="light" class="text-surface-400" /> Integrations</h1>
                <p class="mt-2 max-w-xl text-sm text-surface-500">Send leads straight to your own tools. Keys are stored encrypted and never shown again.</p>
            </div>
            <button v-if="canManage" type="button" class="pill-btn" @click="openNew"><PhPlus :size="16" weight="light" /> Add integration</button>
        </div>

        <div v-if="loading" class="h-32 animate-pulse rounded-3xl bg-black/5 dark:bg-white/5" aria-busy="true" />
        <div v-else-if="!rows.length" class="bezel"><div class="bezel-core flex flex-col items-center px-6 py-12 text-center">
            <span class="flex h-12 w-12 items-center justify-center rounded-2xl bg-primary-500/10 text-primary-600 dark:text-primary-300"><PhPlugsConnected :size="22" weight="light" /></span>
            <p class="mt-4 font-semibold">No integrations yet</p>
            <p class="mt-1 max-w-md text-sm text-surface-500">CSV and Excel export always work. Add a webhook, Google Sheet or CRM to send leads there with one click.</p>
            <button v-if="canManage" type="button" class="pill-btn mt-6" @click="openNew"><PhPlus :size="16" weight="light" /> Add integration</button>
        </div></div>
        <ul v-else class="grid gap-3 md:grid-cols-2">
            <li v-for="r in rows" :key="r.id" class="bezel"><div class="bezel-core space-y-2 p-5">
                <div class="flex items-start justify-between gap-3">
                    <div class="min-w-0">
                        <p class="text-xs text-surface-500">{{ KINDS[r.kind]?.label }}<span v-if="!r.active"> · paused</span></p>
                        <h2 class="truncate font-semibold">{{ r.name }}</h2>
                        <p class="truncate text-xs text-surface-500">{{ r.target }}<span v-if="r.signed"> · signed</span></p>
                    </div>
                    <div v-if="canManage" class="flex shrink-0 gap-1">
                        <button type="button" class="ghost-btn !h-8 text-xs" :disabled="!!busy[r.id]" @click="act(r, 'test')"><PhPaperPlaneTilt :size="14" weight="light" /> Test</button>
                        <button type="button" class="ghost-btn !h-8 text-xs" :disabled="!!busy[r.id]" @click="act(r, 'toggle')">{{ r.active ? 'Pause' : 'Resume' }}</button>
                        <button type="button" class="ghost-btn h-8 w-8 justify-center px-0 hover:!text-red-600" :disabled="!!busy[r.id]" :aria-label="`Delete ${r.name}`" @click="act(r, 'delete')"><PhTrash :size="15" weight="light" /></button>
                    </div>
                </div>
                <p class="text-xs text-surface-500">Last used {{ when(r.last_used_at) }}<span v-if="r.last_result"> · {{ r.last_result }}</span></p>
            </div></li>
        </ul>

        <AiAccessPanel class="pt-4" />

        <Dialog :visible="editing" modal :draggable="false" header="Add integration" class="w-[min(34rem,calc(100vw-2rem))]" @update:visible="(v) => (editing = v)">
            <form id="integration-form" class="space-y-4" novalidate @submit.prevent="save">
                <fieldset class="space-y-2">
                    <legend class="text-[13px] font-medium">Send leads to</legend>
                    <div class="flex flex-wrap gap-2">
                        <button v-for="(k, id) in KINDS" :key="id" type="button" class="chip-toggle" :autofocus="form.kind === id" :aria-pressed="form.kind === id" @click="(form.kind = id), (form.config = {})">{{ k.label }}</button>
                    </div>
                    <p class="text-xs text-surface-500">{{ KINDS[form.kind].hint }}</p>
                </fieldset>
                <div class="space-y-1.5">
                    <label for="in-name" class="text-[13px] font-medium">Name</label>
                    <input id="in-name" v-model="form.name" class="lf-input w-full" maxlength="80" :placeholder="KINDS[form.kind].label" />
                </div>
                <div v-for="[key, label] in KINDS[form.kind].fields" :key="key" class="space-y-1.5">
                    <label :for="`in-${key}`" class="text-[13px] font-medium">{{ label }}</label>
                    <input :id="`in-${key}`" v-model="form.config[key]" class="lf-input w-full" :type="['token', 'api_key', 'secret'].includes(key) ? 'password' : 'text'"
                           autocomplete="off" :aria-invalid="!!errors[`config.${key}`] || undefined" :aria-describedby="`in-${key}-err`" />
                    <p v-if="errors[`config.${key}`]" :id="`in-${key}-err`" class="text-xs text-red-600 dark:text-red-400">{{ errors[`config.${key}`] }}</p>
                </div>
            </form>
            <template #footer>
                <button type="button" class="ghost-btn !h-10 px-4" @click="editing = false">Cancel</button>
                <button type="submit" form="integration-form" class="pill-btn" :disabled="saving">{{ saving ? 'Saving…' : 'Save integration' }}</button>
            </template>
        </Dialog>
    </section>
</template>
