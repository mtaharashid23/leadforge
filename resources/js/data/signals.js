import { PhArrowsClockwise, PhBriefcase, PhBuildings, PhGlobeHemisphereWest, PhMegaphone, PhProhibit, PhStar, PhStorefront } from '@phosphor-icons/vue';

/** Buying signals (spec §10 Timing): label, icon and tone per kind, shared by table, cards and drawer. */
export const SIGNALS = {
    hiring: { label: 'Hiring', icon: PhBriefcase, tone: 'bg-sky-500/12 text-sky-700 dark:text-sky-300' },
    new_listing: { label: 'Newly listed', icon: PhStorefront, tone: 'bg-emerald-500/12 text-emerald-700 dark:text-emerald-300' },
    new_domain: { label: 'New website', icon: PhGlobeHemisphereWest, tone: 'bg-emerald-500/12 text-emerald-700 dark:text-emerald-300' },
    new_company: { label: 'New company', icon: PhBuildings, tone: 'bg-emerald-500/12 text-emerald-700 dark:text-emerald-300' },
    site_changed: { label: 'Website changed', icon: PhArrowsClockwise, tone: 'bg-violet-500/12 text-violet-700 dark:text-violet-300' },
    ads: { label: 'Running ads', icon: PhMegaphone, tone: 'bg-primary-500/12 text-primary-700 dark:text-primary-300' },
    reviews: { label: 'Reviews', icon: PhStar, tone: 'bg-amber-500/12 text-amber-800 dark:text-amber-300' },
    closed: { label: 'Closed', icon: PhProhibit, tone: 'bg-red-500/12 text-red-700 dark:text-red-300' },
};

export const signalOf = (kind) => SIGNALS[kind] ?? { label: kind, icon: PhStar, tone: 'bg-black/5 text-surface-600 dark:bg-white/[0.06] dark:text-surface-300' };
