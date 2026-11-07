<script setup>
import {
    PhArrowSquareOut, PhBuildings, PhCheck, PhCopy, PhEnvelopeSimple, PhFacebookLogo, PhGlobe, PhGoogleLogo, PhInstagramLogo,
    PhLinkedinLogo, PhMapPin, PhMapTrifold, PhPhone, PhProhibit, PhStar, PhTrash, PhWhatsappLogo, PhX,
} from '@phosphor-icons/vue';
import Drawer from 'primevue/drawer';
import Select from 'primevue/select';
import { useToast } from 'primevue/usetoast';
import { computed, ref, watch } from 'vue';
import { http } from '../api/http';
import { useAuthStore } from '../stores/auth';
import { signalOf } from '../data/signals';
import FeedbackButtons from './FeedbackButtons.vue';
import VerdictBadge from './VerdictBadge.vue';

const props = defineProps({ leadId: { type: Number, default: null }, searchId: { type: Number, default: null } });
const emit = defineEmits(['close', 'changed', 'removed', 'feedback']);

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
const sourceLabel = { google_maps: 'Google Maps', osm: 'OpenStreetMap', fsq: 'Foursquare', commoncrawl: 'Common Crawl', website: 'Website', guess: 'Guessed', verifier: 'Verifier' };
const seenIn = (c) => (c.seen_in?.length ? c.seen_in : [c.source]).map((s) => sourceLabel[s] ?? s).join(' + ');

const DIMS = [
    { key: 'fit', label: 'Fit' }, { key: 'need', label: 'Need' }, { key: 'timing', label: 'Timing' },
    { key: 'reach', label: 'Reach' }, { key: 'size', label: 'Size' },
];
const TIER = { strong: 'Strong lead', promising: 'Promising', plausible: 'Plausible', low: 'Low fit' };
// Reasons from the scorer may list audit issue codes ("no_viewport, slow"); show them in words.
const readable = (text) => text.split(', ').map((part) => ISSUE[part] ?? part).join(', ');
const dims = computed(() => DIMS.map((d) => ({
    ...d,
    value: lead.value?.score_breakdown?.dims?.[d.key] ?? null,
    reason: readable(lead.value?.score_breakdown?.reasons?.[d.key] ?? ''),
})));
const provisional = computed(() => lead.value?.score_breakdown?.provisional === true);
const learned = computed(() => lead.value?.score_breakdown?.learned ?? null);

// Opener (icebreaker): the template version is instant and free; the AI one is queued when a provider is on.
const writing = ref('');
async function writeOpener(mode) {
    const id = lead.value.id;
    writing.value = mode;
    try {
        const { data } = await http.post(`/leads/${id}/icebreaker`, { mode });
        if (mode === 'template') {
            lead.value.icebreaker = data.data;
            return;
        }
        const before = lead.value.icebreaker?.at;
        for (let i = 0; i < 20 && props.leadId === id; i++) {
            await new Promise((r) => setTimeout(r, 2000));
            const fresh = (await http.get(`/leads/${id}`)).data.data;
            if (fresh.icebreaker?.source === 'ai' && fresh.icebreaker.at !== before) {
                lead.value.icebreaker = fresh.icebreaker;
                return;
            }
        }
        toast.add({ severity: 'info', summary: 'Still writing', detail: 'The AI opener is taking long; try again shortly.', life: 3500 });
    } catch (e) {
        toast.add({ severity: 'error', summary: 'No opener', detail: e.response?.data?.message ?? 'Try again.', life: 5000 });
    } finally {
        writing.value = '';
    }
}

const ISSUE = {
    no_https: 'No HTTPS', ssl_invalid: 'SSL certificate invalid', ssl_expiring: 'SSL expires soon', no_viewport: 'Not mobile-friendly',
    stale_copyright: 'Looks outdated', slow: 'Slow to load', no_title: 'Missing page title', no_meta_description: 'No search description',
    no_analytics: 'No analytics or ad pixel',
};
const audit = computed(() => lead.value?.site_audit ?? null);
const techGroups = computed(() => {
    const groups = {};
    for (const t of lead.value?.tech ?? []) (groups[t.category] ??= []).push(t);
    return Object.entries(groups);
});
// Opening hours rows from the place page: [day, n, date, [[text, ...]], ...].
const hours = computed(() => (lead.value?.hours ?? []).map((r) => ({ day: r?.[0], text: (r?.[3] ?? []).map((x) => x?.[0]).filter(Boolean).join(', ') || 'Closed' })).filter((r) => r.day));

// Maps Full mode: queue one polite visit of this lead's Google place page, then poll until it lands.
const fetchingFull = ref(false);
async function getFullDetails() {
    const id = lead.value.id;
    const before = lead.value.full_details_at;
    fetchingFull.value = true;
    try {
        await http.post('/leads/full-details', { ids: [id] });
        for (let i = 0; i < 40 && props.leadId === id; i++) {
            await new Promise((r) => setTimeout(r, 3000));
            const { data } = await http.get(`/leads/${id}`);
            if (data.data.full_details_at && data.data.full_details_at !== before) {
                if (props.leadId === id) lead.value = data.data;
                toast.add({ severity: 'success', summary: 'Google details updated', life: 2500 });
                return;
            }
        }
        if (props.leadId === id) toast.add({ severity: 'info', summary: 'Still queued', detail: 'Google lookups run slowly on purpose. Check back in a minute.', life: 4000 });
    } catch (e) {
        toast.add({ severity: 'error', summary: 'Could not request details', detail: e.response?.status === 403 ? 'Your role cannot do this.' : 'Try again.', life: 4000 });
    } finally {
        fetchingFull.value = false;
    }
}

const TECH_CAT = { cms: 'CMS', builder: 'Site builder', ecommerce: 'Shop', analytics: 'Analytics', ads: 'Ads', chat: 'Chat', booking: 'Booking', server: 'Server', framework: 'Framework' };
const provenance = computed(() => Object.entries(lead.value?.provenance ?? {}).filter(([k]) => ['name', 'phone_e164', 'email', 'website', 'address', 'rating'].includes(k)));
const fieldLabel = { name: 'Name', phone_e164: 'Phone', email: 'Email', website: 'Website', address: 'Address', rating: 'Rating' };
const date = (iso) => (iso ? new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : '—');
// "3 days ago" for recent signals, the date for older ones; undated signals say so (they do not score).
const signalWhen = (iso) => {
    if (!iso) return 'undated';
    const days = Math.floor((Date.now() - new Date(iso)) / 86400000);
    return days <= 0 ? 'today' : days === 1 ? 'yesterday' : days <= 60 ? `${days} days ago` : date(iso);
};
// Companies House wording (api-enumerations); anything in trouble is shown in red, unknown wording as-is.
const COMPANY_STATUS = {
    active: 'Active', dissolved: 'Dissolved', liquidation: 'In liquidation', administration: 'In administration', receivership: 'Receiver appointed',
    'voluntary-arrangement': 'Voluntary arrangement', 'insolvency-proceedings': 'Insolvency proceedings', open: 'Open', registered: 'Registered',
};
const companyStatus = (s) => COMPANY_STATUS[s] ?? (s ? s.replace(/-/g, ' ') : 'Unknown');
const companyTrouble = (s) => ['dissolved', 'liquidation', 'administration', 'receivership', 'voluntary-arrangement', 'insolvency-proceedings'].includes(s);
const MATCH_REASON = { 'same postcode': 'registered office at the same postcode', 'same postcode district': 'registered office in the same postcode district' };
// Evidence links come from crawled sites: only ever render http(s) as a link (never javascript: etc.).
const isWebLink = (url) => typeof url === 'string' && /^https?:\/\//i.test(url);
// Well-known public registries get their name instead of a long host.
const KNOWN_HOSTS = { 'find-and-update.company-information.service.gov.uk': 'Companies House', 'lookup.icann.org': 'ICANN lookup' };
const signalHost = (url) => {
    try {
        const host = new URL(url).hostname.replace(/^www\./, '');
        return KNOWN_HOSTS[host] ?? host;
    } catch {
        return '';
    }
};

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
                <div class="sticky top-0 z-10 flex items-start justify-between gap-3 p-6 pb-4" style="background: var(--p-drawer-background)">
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
                    <div class="space-y-3">
                        <div class="flex items-center gap-4">
                            <div class="flex h-16 w-16 shrink-0 flex-col items-center justify-center rounded-2xl bg-primary-500/12 text-primary-700 dark:text-primary-300">
                                <span class="tabular font-mono text-2xl font-medium leading-none">{{ lead.score }}</span>
                                <span class="mt-1 text-[10px] uppercase tracking-wider">score</span>
                            </div>
                            <div class="min-w-0">
                                <p class="text-sm font-medium">{{ TIER[lead.tier] ?? 'Not scored yet' }}</p>
                                <p class="mt-0.5 text-xs text-surface-500">
                                    <template v-if="provisional">Provisional: only {{ Math.round((lead.score_confidence ?? 0) * 100) }}% of signals measured so far</template>
                                    <template v-else-if="lead.score_confidence !== null">Based on {{ Math.round(lead.score_confidence * 100) }}% of signals</template>
                                </p>
                            </div>
                        </div>
                        <p v-if="learned && learned.adjustment" class="text-xs text-surface-500">
                            Your feedback moved this score <span class="font-medium" :class="learned.adjustment > 0 ? 'text-emerald-600 dark:text-emerald-400' : 'text-red-600 dark:text-red-400'">{{ learned.adjustment > 0 ? '+' : '' }}{{ learned.adjustment }}</span>
                            (learned from {{ learned.labels }} labels)
                        </p>
                        <ul class="space-y-1.5" aria-label="Score breakdown">
                            <li v-for="d in dims" :key="d.key" class="grid grid-cols-[4.5rem_1fr] items-center gap-3 text-[13px]">
                                <span class="text-surface-500">{{ d.label }}</span>
                                <div class="flex min-w-0 items-center gap-2.5">
                                    <div class="flex shrink-0 gap-0.5" :aria-label="d.value === null ? 'not measured' : `${d.value} of 5`">
                                        <span v-for="i in 5" :key="i" class="h-1.5 w-3.5 rounded-full" :class="d.value !== null && i <= d.value ? 'bg-primary-500 dark:bg-primary-400' : 'bg-black/[0.07] dark:bg-white/[0.08]'" />
                                    </div>
                                    <span class="truncate text-xs" :class="d.value === null ? 'italic text-surface-400' : 'text-surface-600 dark:text-surface-300'" :title="d.reason">{{ d.value === null ? 'not measured' : d.reason }}</span>
                                </div>
                            </li>
                        </ul>
                    </div>

                    <!-- Buying signals (Timing) -->
                    <div class="space-y-2">
                        <h3 class="text-xs font-medium uppercase tracking-[0.12em] text-surface-500">Buying signals</h3>
                        <ul v-if="lead.signals?.length" class="divide-y divide-black/5 rounded-2xl ring-1 ring-black/5 dark:divide-white/5 dark:ring-white/[0.07]">
                            <li v-for="(sg, i) in lead.signals" :key="i" class="flex items-start gap-3 px-4 py-3">
                                <span class="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg" :class="signalOf(sg.kind).tone">
                                    <component :is="signalOf(sg.kind).icon" :size="15" weight="bold" aria-hidden="true" />
                                </span>
                                <div class="min-w-0 flex-1">
                                    <p class="text-sm leading-snug [overflow-wrap:anywhere]">{{ sg.summary }}</p>
                                    <p class="mt-0.5 text-[11px] text-surface-500">
                                        {{ signalOf(sg.kind).label }} · {{ signalWhen(sg.observed_at) }} · found {{ date(sg.detected_at) }}
                                        <template v-if="isWebLink(sg.evidence_url)"> · <a :href="sg.evidence_url" target="_blank" rel="noopener noreferrer" class="inline-flex items-center gap-0.5 underline decoration-dotted underline-offset-2 hover:text-primary-600 dark:hover:text-primary-300">{{ signalHost(sg.evidence_url) || 'source' }} <PhArrowSquareOut :size="11" weight="bold" /></a></template>
                                    </p>
                                </div>
                            </li>
                        </ul>
                        <p v-else class="rounded-2xl bg-black/[0.03] px-4 py-3 text-xs leading-relaxed text-surface-500 dark:bg-white/[0.03]">
                            No buying signal found yet. Hiring posts, new listings, new websites and website changes show up here with a link to the evidence.
                        </p>
                    </div>

                    <!-- Public company registry (UK: Companies House) -->
                    <div v-if="lead.registration" class="space-y-2">
                        <h3 class="text-xs font-medium uppercase tracking-[0.12em] text-surface-500">Company registry</h3>
                        <div class="space-y-3 rounded-2xl px-4 py-3.5 ring-1 ring-black/5 dark:ring-white/[0.07]">
                            <p v-if="lead.registration.outcome === 'dissolved'" class="rounded-xl bg-red-500/10 px-3 py-2 text-xs leading-relaxed text-red-700 dark:text-red-300" role="note">
                                A company with this exact name at this postcode was dissolved{{ lead.registration.ceased_on ? ` on ${date(lead.registration.ceased_on)}` : '' }}. The listing may be out of date: check the business still trades before contacting it.
                            </p>
                            <div class="flex items-start gap-3">
                                <span class="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg" :class="lead.registration.outcome === 'dissolved' ? 'bg-red-500/12 text-red-700 dark:text-red-300' : 'bg-emerald-500/12 text-emerald-700 dark:text-emerald-300'">
                                    <PhBuildings :size="15" weight="bold" aria-hidden="true" />
                                </span>
                                <div class="min-w-0 flex-1">
                                    <p class="text-sm font-medium leading-snug [overflow-wrap:anywhere]">{{ lead.registration.legal_name || lead.name }}</p>
                                    <p class="mt-0.5 flex flex-wrap items-center gap-x-1.5 text-[11px] text-surface-500">
                                        <span class="font-mono tabular">No. {{ lead.registration.company_number }}</span>
                                        <span aria-hidden="true">·</span>
                                        <span class="font-medium" :class="companyTrouble(lead.registration.company_status) ? 'text-red-600 dark:text-red-400' : lead.registration.company_status === 'active' ? 'text-emerald-700 dark:text-emerald-400' : ''">{{ companyStatus(lead.registration.company_status) }}</span>
                                        <template v-if="lead.registration.incorporated_on"><span aria-hidden="true">·</span><span>incorporated {{ date(lead.registration.incorporated_on) }}</span></template>
                                    </p>
                                </div>
                            </div>
                            <ul v-if="lead.registration.sic_codes?.length" class="space-y-1" aria-label="Industry (SIC) codes">
                                <li v-for="c in lead.registration.sic_codes" :key="c.code" class="flex gap-2 text-xs leading-snug">
                                    <span class="font-mono tabular shrink-0 text-surface-500">{{ c.code }}</span>
                                    <span class="min-w-0 text-surface-600 [overflow-wrap:anywhere] dark:text-surface-300">{{ c.label || 'Industry code' }}</span>
                                </li>
                            </ul>
                            <p v-if="lead.registration.registered_address" class="text-xs leading-relaxed text-surface-500 [overflow-wrap:anywhere]">Registered office: {{ lead.registration.registered_address }}</p>
                            <p class="text-[11px] leading-relaxed text-surface-500">
                                Matched by name, {{ MATCH_REASON[lead.registration.match_reason] ?? lead.registration.match_reason }} · checked {{ date(lead.registration.fetched_at) }}
                                <template v-if="isWebLink(lead.registration.source_url)"> · <a :href="lead.registration.source_url" target="_blank" rel="noopener noreferrer" class="inline-flex items-center gap-0.5 underline decoration-dotted underline-offset-2 hover:text-primary-600 dark:hover:text-primary-300">Companies House <PhArrowSquareOut :size="11" weight="bold" /></a></template>
                            </p>
                        </div>
                    </div>

                    <div v-if="auth.can('leads.edit')" class="space-y-2">
                        <h3 class="text-xs font-medium uppercase tracking-[0.12em] text-surface-500">Is this a good lead for you?</h3>
                        <FeedbackButtons :lead-id="lead.id" :search-id="searchId" :feedback="lead.feedback" @changed="(fb) => ((lead.feedback = fb), emit('feedback', lead.id, fb))" />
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
                                    <div class="flex min-w-0 items-center gap-2">
                                        <a :href="c.kind === 'email' ? `mailto:${c.value}` : c.kind === 'whatsapp' ? `https://wa.me/${c.value.replace('+', '')}` : `tel:${c.value}`" class="truncate text-sm hover:text-primary-600 dark:hover:text-primary-300" :class="c.verdict === 'invalid' && 'text-surface-400 line-through'" :target="c.kind === 'whatsapp' ? '_blank' : undefined" rel="noopener">{{ c.value }}</a>
                                        <VerdictBadge :verdict="c.verdict" compact />
                                    </div>
                                    <p class="text-[11px] text-surface-500">
                                        <template v-if="c.origin === 'guessed'">Guessed role address, not published by the business</template>
                                        <template v-else>{{ seenIn(c) }} · {{ date(c.checked_at) }}</template>
                                    </p>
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

                    <!-- Opener -->
                    <div v-if="auth.can('leads.edit')" class="space-y-2">
                        <div class="flex flex-wrap items-center justify-between gap-2">
                            <h3 class="text-xs font-medium uppercase tracking-[0.12em] text-surface-500">First message</h3>
                            <div class="flex gap-1">
                                <button type="button" class="ghost-btn !h-8 text-xs" :disabled="!!writing" @click="writeOpener('template')">{{ writing === 'template' ? 'Writing…' : lead.icebreaker ? 'Rewrite' : 'Write opener' }}</button>
                                <button type="button" class="ghost-btn !h-8 text-xs" :disabled="!!writing" title="Needs a free AI key or local model" @click="writeOpener('ai')">{{ writing === 'ai' ? 'AI writing…' : 'AI version' }}</button>
                            </div>
                        </div>
                        <div v-if="lead.icebreaker" class="flex items-start gap-2 rounded-2xl bg-black/[0.03] p-3 text-sm leading-relaxed dark:bg-white/[0.04]">
                            <p class="flex-1">{{ lead.icebreaker.text }}</p>
                            <button type="button" class="ghost-btn h-8 w-8 shrink-0 justify-center px-0" :aria-label="'Copy opener'" @click="copy(lead.icebreaker.text)">
                                <component :is="copied === lead.icebreaker.text ? PhCheck : PhCopy" :size="15" weight="light" />
                            </button>
                        </div>
                        <p v-if="lead.icebreaker" class="text-[11px] text-surface-500">{{ lead.icebreaker.source === 'ai' ? 'Written by AI from the facts above' : 'Built from the facts above' }} · edit before sending</p>
                    </div>

                    <!-- Opening hours + Full mode -->
                    <div v-if="hours.length || (lead.has_google_listing && auth.can('searches.run'))" class="space-y-2">
                        <div class="flex items-center justify-between gap-3">
                            <h3 class="text-xs font-medium uppercase tracking-[0.12em] text-surface-500">Opening hours</h3>
                            <button v-if="lead.has_google_listing && auth.can('searches.run')" type="button" class="ghost-btn !h-8 text-xs" :disabled="fetchingFull" @click="getFullDetails">
                                <PhGoogleLogo :size="14" weight="light" /> {{ fetchingFull ? 'Fetching…' : lead.full_details_at ? 'Refresh from Google' : 'Get full Google details' }}
                            </button>
                        </div>
                        <ul v-if="hours.length" class="space-y-1 text-[13px]">
                            <li v-for="h in hours" :key="h.day" class="flex justify-between gap-3"><span class="text-surface-500">{{ h.day }}</span><span>{{ h.text }}</span></li>
                        </ul>
                        <p v-else class="text-xs text-surface-500">Not fetched yet. One slow, polite visit to the Google listing fills in hours and any missing phone or website.</p>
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

                    <!-- Website health -->
                    <div v-if="audit" class="space-y-2">
                        <h3 class="text-xs font-medium uppercase tracking-[0.12em] text-surface-500">Website health</h3>
                        <div class="rounded-2xl p-4 ring-1 ring-black/5 dark:ring-white/[0.07]">
                            <p v-if="!audit.issues?.length" class="text-sm">No problems found on the homepage.</p>
                            <ul v-else class="flex flex-wrap gap-1.5" aria-label="Website issues">
                                <li v-for="i in audit.issues" :key="i" class="rounded-full bg-amber-500/12 px-2.5 py-1 text-xs text-amber-800 dark:text-amber-300">{{ ISSUE[i] ?? i }}</li>
                            </ul>
                            <dl class="mt-3 grid grid-cols-3 gap-2 text-center text-[11px] text-surface-500">
                                <div class="flex flex-col-reverse rounded-lg bg-black/[0.03] py-1.5 dark:bg-white/[0.04]"><dt>Response</dt><dd class="tabular font-mono text-sm text-surface-800 dark:text-surface-100">{{ audit.ttfb_ms ?? '—' }}<span v-if="audit.ttfb_ms !== null" class="text-[10px]"> ms</span></dd></div>
                                <div class="flex flex-col-reverse rounded-lg bg-black/[0.03] py-1.5 dark:bg-white/[0.04]"><dt>Page size</dt><dd class="tabular font-mono text-sm text-surface-800 dark:text-surface-100">{{ audit.page_kb ?? '—' }}<span class="text-[10px]"> KB</span></dd></div>
                                <div class="flex flex-col-reverse rounded-lg bg-black/[0.03] py-1.5 dark:bg-white/[0.04]"><dt>SSL days left</dt><dd class="tabular font-mono text-sm text-surface-800 dark:text-surface-100">{{ audit.ssl_days_left ?? (audit.https ? '—' : 'none') }}</dd></div>
                            </dl>
                        </div>
                        <div v-if="techGroups.length" class="flex flex-wrap gap-1.5 pt-1" aria-label="Detected technology">
                            <span v-for="[cat, items] in techGroups" :key="cat" class="inline-flex items-center gap-1.5 rounded-full bg-black/[0.04] px-2.5 py-1 text-xs dark:bg-white/[0.06]">
                                <span class="text-surface-500">{{ TECH_CAT[cat] ?? cat }}</span>
                                <span>{{ items.map((t) => t.name + (t.version ? ' ' + t.version : '')).join(', ') }}</span>
                            </span>
                        </div>
                    </div>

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
