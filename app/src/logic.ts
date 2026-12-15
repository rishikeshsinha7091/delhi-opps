// Pure functions (no React, no storage) so they can be unit-tested.
import type { Filters, Listing, RegionFilter, Snapshot, SortKey, UserState } from './types';

const LISTING_TYPES = new Set(['internship', 'hackathon', 'event']);

/** Validate a downloaded listings.json. Throws on anything unusable; drops malformed items. */
export function parseSnapshot(raw: unknown): Snapshot {
  if (!raw || typeof raw !== 'object' || !Array.isArray((raw as Snapshot).items)) {
    throw new Error('listings.json has no items array');
  }
  const r = raw as Snapshot;
  const items = r.items.filter(
    (i): i is Listing =>
      !!i &&
      typeof i.id === 'string' &&
      typeof i.title === 'string' &&
      typeof i.link === 'string' &&
      LISTING_TYPES.has(i.type),
  );
  return {
    schema_version: r.schema_version ?? 1,
    generated_at: r.generated_at ?? null,
    count: items.length,
    items: items.map((i) => ({ ...i, checked_by: i.checked_by === 'keyword' ? 'keyword' : 'ai' })),
  };
}

const REMOTE = ['remote', 'work from home', 'wfh', 'online', 'virtual', 'anywhere'];

// Words that place a listing in India: the country, regions, and the cities
// and states that show up in listings. Matched as whole words.
const INDIA = [
  'india', 'pan-india', 'pan india', 'ncr', 'delhi', 'new delhi', 'noida', 'greater noida', 'gurgaon',
  'gurugram', 'ghaziabad', 'faridabad', 'bangalore', 'bengaluru', 'hyderabad', 'secunderabad', 'chennai',
  'mumbai', 'navi mumbai', 'thane', 'pune', 'kolkata', 'ahmedabad', 'gandhinagar', 'vadodara', 'surat',
  'vapi', 'jaipur', 'lucknow', 'kanpur', 'chandigarh', 'mohali', 'indore', 'bhopal', 'nagpur', 'kochi',
  'cochin', 'thiruvananthapuram', 'trivandrum', 'coimbatore', 'madurai', 'mysore', 'mysuru', 'mangalore',
  'visakhapatnam', 'vizag', 'bhubaneswar', 'patna', 'ranchi', 'guwahati', 'dehradun', 'goa', 'tamil nadu',
  'karnataka', 'kerala', 'maharashtra', 'gujarat', 'telangana', 'andhra pradesh', 'uttar pradesh',
  'rajasthan', 'haryana', 'punjab', 'west bengal', 'odisha', 'bihar', 'madhya pradesh', 'roorkee',
  'kharagpur', 'iit', 'nit', 'iiit',
];
const INDIA_RE = new RegExp(`\\b(${INDIA.map((w) => w.replace(/[-\s]/g, '[-\\s]')).join('|')})\\b`, 'i');

export type Region = 'india' | 'remote';

/**
 * The listing's category: 'remote' if it can be done remotely, 'india' if it is
 * in India (on-site or hybrid), otherwise null: it is ignored by the app
 * (no location given, or abroad and on-site).
 */
export function regionOf(item: Pick<Listing, 'location' | 'mode'>): Region | null {
  const loc = (item.location ?? '').toLowerCase();
  if (item.mode === 'remote' || REMOTE.some((w) => loc.includes(w))) return 'remote';
  if (INDIA_RE.test(loc)) return 'india';
  return null;
}

/** Whole days from `today` (YYYY-MM-DD) until the deadline; null if there is none. */
export function daysLeft(deadline: string | null, today: string): number | null {
  if (!deadline || !/^\d{4}-\d{2}-\d{2}/.test(deadline)) return null;
  const ms = Date.parse(deadline.slice(0, 10) + 'T00:00:00Z') - Date.parse(today + 'T00:00:00Z');
  return Math.round(ms / 86400000);
}

/** Today's date in India (the pipeline expires items on IST dates). */
export function todayIST(now: Date = new Date()): string {
  return new Date(now.getTime() + 5.5 * 3600 * 1000).toISOString().slice(0, 10);
}

/**
 * "New" from the user's point of view: first seen by the pipeline after the user's
 * previous visit. Before the first visit, fall back to the pipeline's own flag.
 */
export function isNewForUser(item: Listing, previousVisit: string | null): boolean {
  if (!previousVisit) return item.is_new;
  return item.first_seen > previousVisit;
}

export function applyFilters(
  items: Listing[],
  f: Filters,
  state: Record<string, UserState>,
): Listing[] {
  return items.filter((i) => {
    const s = state[i.id];
    if (f.view === 'saved' && !s?.saved) return false;
    if (f.view === 'applied' && !s?.applied) return false;
    if (f.view === 'feed' && !f.showUnverified && i.checked_by === 'keyword') return false;
    if (f.type !== 'all' && i.type !== f.type) return false;
    if (regionOf(i) !== f.region) return false; // also drops listings in neither category
    return true;
  });
}

export function sortItems(items: Listing[], sort: SortKey): Listing[] {
  const copy = [...items];
  const byRelevance = (a: Listing, b: Listing) =>
    Number(a.checked_by === 'keyword') - Number(b.checked_by === 'keyword') ||
    b.relevance - a.relevance;
  if (sort === 'deadline') {
    // Soonest deadline first; items without a deadline go last, by relevance.
    copy.sort((a, b) => {
      if (a.deadline && b.deadline) return a.deadline.localeCompare(b.deadline) || byRelevance(a, b);
      if (a.deadline) return -1;
      if (b.deadline) return 1;
      return byRelevance(a, b);
    });
  } else if (sort === 'newest') {
    copy.sort((a, b) => b.first_seen.localeCompare(a.first_seen) || byRelevance(a, b));
  } else {
    copy.sort(byRelevance);
  }
  return copy;
}

/** AI-checked listings in `next` whose IDs were not in `previousIds` (for alerts). */
export function newlyAdded(previousIds: Set<string>, next: Listing[]): Listing[] {
  if (previousIds.size === 0) return []; // first download: don't alert about everything
  return next.filter((i) => !previousIds.has(i.id) && i.checked_by === 'ai');
}

export function alertText(added: Listing[]): { title: string; body: string } | null {
  if (added.length === 0) return null;
  const top = [...added].sort((a, b) => b.relevance - a.relevance)[0];
  const title =
    added.length === 1 ? 'New opportunity on DelhiOpps' : `${added.length} new opportunities on DelhiOpps`;
  const body = top.org ? `${top.title} · ${top.org}` : top.title;
  return { title, body: added.length > 1 ? `${body} and more` : body };
}

/** "3 h ago"-style label for the last refresh. */
export function timeAgo(iso: string | null, now: Date = new Date()): string {
  if (!iso) return 'never';
  const mins = Math.max(0, Math.round((now.getTime() - Date.parse(iso)) / 60000));
  if (mins < 1) return 'just now';
  if (mins < 60) return `${mins} min ago`;
  const hours = Math.round(mins / 60);
  if (hours < 48) return `${hours} h ago`;
  return `${Math.round(hours / 24)} days ago`;
}

export function formatDeadline(deadline: string | null, today: string): string | null {
  const d = daysLeft(deadline, today);
  if (d === null || !deadline) return null;
  const date = new Date(deadline.slice(0, 10) + 'T00:00:00Z').toLocaleDateString('en-IN', {
    day: 'numeric',
    month: 'short',
    timeZone: 'UTC',
  });
  if (d < 0) return `Closed ${date}`;
  if (d === 0) return `Apply by today (${date})`;
  return `Apply by ${date} · ${d} day${d === 1 ? '' : 's'} left`;
}

const MODE_LABEL: Record<NonNullable<Listing['mode']>, string> = {
  onsite: 'On-site',
  remote: 'Remote',
  hybrid: 'Hybrid',
};

/** "Noida · On-site"; drops the mode when the location already says it ("Remote · remote"). */
export function whereText(item: Pick<Listing, 'location' | 'mode'>): string | null {
  const loc = item.location?.trim() || null;
  const mode = item.mode ? MODE_LABEL[item.mode] : null;
  if (loc && mode && loc.toLowerCase().includes(item.mode as string)) return loc;
  return [loc, mode].filter(Boolean).join(' · ') || null;
}

const SOURCE_LABEL: Record<string, string> = {
  internshala: 'Internshala',
  unstop: 'Unstop',
  devfolio: 'Devfolio',
  hack2skill: 'Hack2skill',
  tavily: 'Web search',
};

/** Human label for the pipeline's source id ("careers:Synopsys" → "Synopsys careers"). */
export function sourceLabel(source: string): string {
  if (source.startsWith('careers:')) return `${source.slice('careers:'.length)} careers`;
  const base = source.split(':')[0];
  return SOURCE_LABEL[base] ?? base;
}
