<script setup>
import {
    PhArrowSquareOut, PhCheck, PhCopy, PhEnvelopeSimple, PhFacebookLogo, PhGlobe, PhGoogleLogo, PhInstagramLogo,
    PhLinkedinLogo, PhMapPin, PhMapTrifold, PhPhone, PhProhibit, PhStar, PhTrash, PhWhatsappLogo, PhX,
} from '@phosphor-icons/vue';
import Drawer from 'primevue/drawer';
import Select from 'primevue/select';
import { useToast } from 'primevue/usetoast';
import { computed, ref, watch } from 'vue';
import { http } from '../api/http';
import { useAuthStore } from '../stores/auth';

const props = defineProps({ leadId: { type: Number, default: null } });
const emit = defineEmits(['close', 'changed', 'removed']);

const auth = useAuthStore();
const toast = useToast();
const lead = ref(null);
const loading = ref(false);
const error = ref('');
const copied = ref('');
const confirming = ref(null); // 'suppress' | 'delete'
const busy = ref(false);

const visible = computed({ get: () => props.leadId !== null, set: (v) => !v && emit('close') });
const STATUSES = ['new', 'contacted', 'replied', 'won', 'lost'].map((s) => ({ label: s[0].toUpperCase() + s.slice(1), value: s }));

watch(() => props.leadId, async (id) => {
    lead.value = null;
    confirming.value = null;
    if (!id) return;
    loading.value = true;
    error.value = '';
    try {
        const { data } = await http.get(`/leads/${id}`);
        if (id === props.leadId) lead.value = data.data;
    } catch (e) {
        if (id === props.leadId) error.value = e.response?.status === 404 ? 'This lead no longer exists.' : 'Could not load this lead.';
    } finally {
        if (id === props.leadId) loading.value = false;
    }
}, { immediate: true });

const byKind = (kind) => (lead.value?.contacts ?? []).filter((c) => c.kind === kind);
const socialIcon = { facebook: PhFacebookLogo, instagram: PhInstagramLogo, linkedin: PhLinkedinLogo };
const sourceLabel = { google_maps: 'Google Maps', osm: 'OpenStreetMap', website: 'Website' };
const provenance = computed(() => Object.entries(lead.value?.provenance ?? {}).filter(([k]) => ['name', 'phone_e164', 'email', 'website', 'address', 'rating'].includes(k)));
const fieldLabel = { name: 'Name', phone_e164: 'Phone', email: 'Email', website: 'Website', address: 'Address', rating: 'Rating' };
const date = (iso) => (iso ? new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : '—');

async function copy(value) {
    try {
        await navigator.clipboard.writeText(value);
        copied.value = value;
        setTimeout(() => copied.value === value && (copied.value = ''), 1500);
    } catch {
        toast.add({ severity: 'error', summary: 'Copy failed', detail: 'Your browser blocked clipboard access.', life: 3000 });
    }
}

async function setStatus(status) {
    const prev = lead.value.status;
    lead.value.status = status;
    try {
        await http.patch(`/leads/${lead.value.id}`, { status });
        emit('changed', { id: lead.value.id, status });
    } catch {
        lead.value.status = prev;
        toast.add({ severity: 'error', summary: 'Status not saved', detail: 'Try again.', life: 4000 });
    }
}

async function run(action) {
    busy.value = true;
    try {
        if (action === 'suppress') await http.post(`/leads/${lead.value.id}/suppress`, { reason: 'Marked do-not-contact' });
        else await http.delete(`/leads/${lead.value.id}`);
        toast.add({ severity: 'success', summary: action === 'suppress' ? 'Marked do not contact' : 'Lead deleted', detail: 'It will not appear in lists or exports again.', life: 3500 });
        emit('removed', lead.value.id);
        emit('close');
    } catch (e) {
        toast.add({ severity: 'error', summary: 'Action failed', detail: e.response?.status === 403 ? 'Your role cannot do this.' : 'Try again.', life: 4000 });
    } finally {
        busy.value = false;
        confirming.value = null;
    }
}
</script>

<template>
    <Drawer v-model:visible="visible" position="right" :show-close-icon="false" class="!w-full sm:!w-[30rem]" :pt="{ root: { class: '!border-0' } }">
        <template #container="{ closeCallback }">
            <div class="flex h-full flex-col overflow-y-auto">
                <div class="sticky top-0 z-10 flex items-start justify-between gap-3 bg-inherit p-6 pb-4">
                    <div v-if="lead" class="min-w-0">
                        <p class="text-xs text-surface-500">{{ lead.category || 'Business' }}</p>
                        <h2 class="mt-1 text-xl font-semibold leading-tight tracking-tight">{{ lead.name }}</h2>
                    </div>
                    <div v-else class="h-12 w-48 animate-pulse rounded-lg bg-black/5 dark:bg-white/5" />
                    <button type="button" class="ghost-btn w-9 shrink-0 justify-center px-0" aria-label="Close" @click="closeCallback"><PhX :size="18" weight="light" /></button>
                </div>

                <p v-if="error" class="mx-6 rounded-xl bg-red-500/10 px-3 py-2.5 text-sm text-red-700 dark:text-red-300" role="alert">{{ error }}</p>

                <div v-else-if="loading || !lead" class="space-y-3 px-6" aria-busy="true">
                    <div v-for="i in 5" :key="i" class="h-12 animate-pulse rounded-xl bg-black/5 dark:bg-white/5" />
                </div>

                <div v-else class="flex-1 space-y-6 px-6 pb-6">
                    <!-- Score + status -->
                    <div class="flex items-center gap-4">
                        <div class="flex h-16 w-16 shrink-0 flex-col items-center justify-center rounded-2xl bg-primary-500/12 text-primary-700 dark:text-primary-300">
                            <span class="tabular font-mono text-2xl font-medium leading-none">{{ lead.score }}</span>
                            <span class="mt-1 text-[10px] uppercase tracking-wider">score</span>
                        </div>
                        <div class="grid flex-1 grid-cols-4 gap-1.5 text-center text-[11px] text-surface-500">
                            <div v-for="(v, k) in { Reach: lead.score_breakdown?.reach, Site: lead.score_breakdown?.website, Proof: lead.score_breakdown?.evidence, Fit: lead.score_breakdown?.fit }" :key="k" class="rounded-lg bg-black/[0.03] py-1.5 dark:bg-white/[0.04]">
                                <div class="tabular font-mono text-sm text-surface-800 dark:text-surface-100">{{ v ?? 0 }}</div>
                                {{ k }}
                            </div>
                        </div>
                    </div>

                    <div class="flex items-center justify-between gap-3">
                        <label for="lead-status" class="text-[13px] font-medium">Pipeline status</label>
                        <Select v-if="auth.can('leads.edit') && lead.status !== 'suppressed'" input-id="lead-status" :model-value="lead.status" :options="STATUSES" option-label="label" option-value="value" class="w-40" @update:model-value="setStatus" />
                        <span v-else class="text-sm capitalize text-surface-500">{{ lead.status }}</span>
                    </div>

                    <!-- Contacts -->
                    <div class="space-y-2">
                        <h3 class="text-xs font-medium uppercase tracking-[0.12em] text-surface-500">Contact</h3>
                        <ul class="divide-y divide-black/5 rounded-2xl ring-1 ring-black/5 dark:divide-white/5 dark:ring-white/[0.07]">
                            <li v-for="c in [...byKind('email'), ...byKind('phone'), ...byKind('whatsapp')]" :key="c.kind + c.value" class="flex items-center gap-3 px-4 py-3">
                                <component :is="{ email: PhEnvelopeSimple, phone: PhPhone, whatsapp: PhWhatsappLogo }[c.kind]" :size="18" weight="light" class="shrink-0 text-surface-400" />
                                <div class="min-w-0 flex-1">
                                    <a :href="c.kind === 'email' ? `mailto:${c.value}` : c.kind === 'whatsapp' ? `https://wa.me/${c.value.replace('+', '')}` : `tel:${c.value}`" class="block truncate text-sm hover:text-primary-600 dark:hover:text-primary-300" :target="c.kind === 'whatsapp' ? '_blank' : undefined" rel="noopener">{{ c.value }}</a>
                                    <p class="text-[11px] text-surface-500">{{ sourceLabel[c.source] ?? c.source }} · {{ date(c.checked_at) }}</p>
                                </div>
                                <button type="button" class="ghost-btn h-8 w-8 justify-center px-0" :aria-label="`Copy ${c.value}`" @click="copy(c.value)">
                                    <component :is="copied === c.value ? PhCheck : PhCopy" :size="15" weight="light" />
                                </button>
                            </li>
                            <li v-if="!byKind('email').length && !byKind('phone').length && !byKind('whatsapp').length" class="px-4 py-3 text-sm text-surface-500">
                                {{ lead.enrich_status === 'pending' ? 'Still checking the website for contacts…' : 'No public contact found yet.' }}
                            </li>
                        </ul>
                    </div>

                    <!-- Links -->
                    <div class="flex flex-wrap gap-2">
                        <a v-if="lead.website" :href="lead.website" target="_blank" rel="noopener nofollow" class="chip-toggle"><PhGlobe :size="15" weight="light" /> {{ lead.domain || 'Website' }} <PhArrowSquareOut :size="12" weight="light" /></a>
                        <a v-if="lead.maps_url" :href="lead.maps_url" target="_blank" rel="noopener" class="chip-toggle"><PhGoogleLogo :size="15" weight="light" /> Maps</a>
                        <a v-if="lead.osm_url" :href="lead.osm_url" target="_blank" rel="noopener" class="chip-toggle"><PhMapTrifold :size="15" weight="light" /> OSM</a>
                        <a v-for="s in byKind('social')" :key="s.value" :href="s.value" target="_blank" rel="noopener nofollow" class="chip-toggle capitalize">
                            <component :is="socialIcon[s.label] ?? PhGlobe" :size="15" weight="light" /> {{ s.label }}
                        </a>
                    </div>

                    <!-- Details -->
                    <dl class="grid grid-cols-2 gap-x-4 gap-y-3 text-sm">
                        <div class="col-span-2 flex gap-2"><PhMapPin :size="16" weight="light" class="mt-0.5 shrink-0 text-surface-400" /><dd>{{ lead.address || 'No address listed' }}</dd></div>
                        <div><dt class="text-xs text-surface-500">Rating</dt><dd class="flex items-center gap-1"><PhStar v-if="lead.rating" :size="14" weight="fill" class="text-amber-400" /> {{ lead.rating ?? '—' }} <span v-if="lead.review_count" class="text-surface-500">({{ lead.review_count }})</span></dd></div>
                        <div><dt class="text-xs text-surface-500">Website check</dt><dd class="capitalize">{{ lead.enrich_status }}<span v-if="lead.enrich_note && lead.enrich_note !== 'ok'" class="text-surface-500"> · {{ lead.enrich_note.replace('_', ' ') }}</span></dd></div>
                    </dl>

                    <!-- Provenance -->
                    <div v-if="provenance.length" class="space-y-2">
                        <h3 class="text-xs font-medium uppercase tracking-[0.12em] text-surface-500">Where each field came from</h3>
                        <ul class="space-y-1.5 text-[13px]">
                            <li v-for="[field, p] in provenance" :key="field" class="flex justify-between gap-3">
                                <span class="text-surface-500">{{ fieldLabel[field] }}</span>
                                <span>{{ sourceLabel[p.source] ?? p.source }} · {{ date(p.at) }}</span>
                            </li>
                        </ul>
                    </div>

                    <!-- Danger zone -->
                    <div v-if="auth.can('compliance.manage') || auth.can('leads.delete')" class="space-y-3 border-t border-black/5 pt-5 dark:border-white/5">
                        <div v-if="confirming" class="rounded-2xl bg-red-500/[0.07] p-4 text-sm" role="alertdialog" aria-labelledby="confirm-title">
                            <p id="confirm-title" class="font-medium">{{ confirming === 'delete' ? 'Delete this lead?' : 'Mark as do not contact?' }}</p>
                            <p class="mt-1 text-surface-500">Its domain, email and phone go on your suppression list, so it never comes back in searches or exports.</p>
                            <div class="mt-3 flex justify-end gap-2">
                                <button type="button" class="ghost-btn" @click="confirming = null">Cancel</button>
                                <button type="button" class="inline-flex h-9 items-center rounded-full bg-red-600 px-4 text-sm font-medium text-white hover:bg-red-700 disabled:opacity-60" :disabled="busy" @click="run(confirming)">
                                    {{ busy ? 'Working…' : confirming === 'delete' ? 'Delete' : 'Suppress' }}
                                </button>
                            </div>
                        </div>
                        <div v-else class="flex flex-wrap gap-2">
                            <button v-if="auth.can('compliance.manage') && lead.status !== 'suppressed'" type="button" class="ghost-btn" @click="confirming = 'suppress'"><PhProhibit :size="16" weight="light" /> Do not contact</button>
                            <button v-if="auth.can('leads.delete')" type="button" class="ghost-btn hover:!text-red-600" @click="confirming = 'delete'"><PhTrash :size="16" weight="light" /> Delete lead</button>
                        </div>
                    </div>
                </div>
            </div>
        </template>
    </Drawer>
</template>
