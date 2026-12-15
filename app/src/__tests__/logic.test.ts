import {
  alertText,
  applyFilters,
  daysLeft,
  formatDeadline,
  isNewForUser,
  newlyAdded,
  parseSnapshot,
  regionOf,
  sortItems,
  timeAgo,
  todayIST,
  sourceLabel,
  whereText,
} from '../logic';
import type { Filters, Listing } from '../types';

function item(id: string, over: Partial<Listing> = {}): Listing {
  return {
    id,
    title: `Title ${id}`,
    org: 'Acme',
    type: 'internship',
    location: 'Noida',
    mode: 'onsite',
    deadline: null,
    stipend: null,
    link: `https://x.com/${id}`,
    summary: '',
    domain: 'vlsi',
    relevance: 70,
    source: 'test',
    first_seen: '2026-12-13T00:30:00Z',
    last_seen: '2026-12-13T00:30:00Z',
    is_new: false,
    checked_by: 'ai',
    ...over,
  };
}

const base: Filters = { type: 'all', region: 'india', view: 'feed', sort: 'relevance', showUnverified: false };

describe('parseSnapshot', () => {
  it('keeps valid items and drops malformed ones', () => {
    const s = parseSnapshot({
      generated_at: 'g',
      items: [item('a'), { id: 'b' }, item('c', { type: 'job' as never }), null],
    });
    expect(s.items.map((i) => i.id)).toEqual(['a']);
    expect(s.count).toBe(1);
  });
  it('defaults checked_by to ai for older files', () => {
    const old = { ...item('a') } as Partial<Listing>;
    delete old.checked_by;
    expect(parseSnapshot({ items: [old] }).items[0].checked_by).toBe('ai');
  });
  it('rejects junk', () => {
    expect(() => parseSnapshot('OK')).toThrow();
    expect(() => parseSnapshot({})).toThrow();
  });
});

describe('regionOf', () => {
  it.each([
    ['Noida', null, 'india'],
    ['Delhi, Gurgaon, Chennai', 'onsite', 'india'],
    ['Bangalore', 'hybrid', 'india'],
    ['Bengaluru, India', 'onsite', 'india'],
    ['India (offline venue unspecified)', 'onsite', 'india'],
    ['Pan-India', null, 'india'],
    ['Coimbatore, Tamil Nadu', 'onsite', 'india'],
    ['Remote', null, 'remote'],
    ['Work from home', null, 'remote'],
    [null, 'remote', 'remote'],
    ['Noida', 'remote', 'remote'],
    ['Hsinchu, Taiwan', 'onsite', null],
    ['San Jose, CA', 'hybrid', null],
    [null, null, null],
    ['Indianapolis', 'onsite', null],
  ])('%s / %s -> %s', (location, mode, expected) => {
    expect(regionOf({ location, mode } as Listing)).toBe(expected);
  });
});

describe('dates', () => {
  it('daysLeft', () => {
    expect(daysLeft('2026-12-20', '2026-12-13')).toBe(7);
    expect(daysLeft('2026-12-13', '2026-12-13')).toBe(0);
    expect(daysLeft('2026-12-10', '2026-12-13')).toBe(-3);
    expect(daysLeft(null, '2026-12-13')).toBeNull();
    expect(daysLeft('soon', '2026-12-13')).toBeNull();
  });
  it('todayIST rolls over at IST midnight', () => {
    expect(todayIST(new Date('2026-12-13T18:29:00Z'))).toBe('2026-12-13');
    expect(todayIST(new Date('2026-12-13T18:31:00Z'))).toBe('2026-12-14');
  });
  it('formatDeadline', () => {
    expect(formatDeadline('2026-12-14', '2026-12-13')).toMatch(/1 day left$/);
    expect(formatDeadline('2026-12-13', '2026-12-13')).toMatch(/^Apply by today/);
    expect(formatDeadline('2026-12-01', '2026-12-13')).toMatch(/^Closed/);
    expect(formatDeadline(null, '2026-12-13')).toBeNull();
  });
  it('timeAgo', () => {
    const now = new Date('2026-12-13T12:00:00Z');
    expect(timeAgo(null, now)).toBe('never');
    expect(timeAgo('2026-12-13T11:59:50Z', now)).toBe('just now');
    expect(timeAgo('2026-12-13T11:15:00Z', now)).toBe('45 min ago');
    expect(timeAgo('2026-12-13T06:00:00Z', now)).toBe('6 h ago');
    expect(timeAgo('2026-12-10T12:00:00Z', now)).toBe('3 days ago');
  });
});

describe('isNewForUser', () => {
  it('uses the previous visit when known', () => {
    const a = item('a', { first_seen: '2026-12-13T06:30:00Z', is_new: false });
    expect(isNewForUser(a, '2026-12-13T05:00:00Z')).toBe(true);
    expect(isNewForUser(a, '2026-12-13T07:00:00Z')).toBe(false);
  });
  it('falls back to the pipeline flag on first launch', () => {
    expect(isNewForUser(item('a', { is_new: true }), null)).toBe(true);
    expect(isNewForUser(item('a', { is_new: false }), null)).toBe(false);
  });
});

describe('applyFilters', () => {
  const items = [
    item('ncr-intern'),
    item('remote-hack', { type: 'hackathon', location: 'Online', mode: 'remote' }),
    item('blr-event', { type: 'event', location: 'Bangalore' }),
    item('kw', { checked_by: 'keyword' }),
    item('abroad', { location: 'Hsinchu, Taiwan', mode: 'onsite' }),
  ];
  const ids = (f: Partial<Filters>, state = {}) => applyFilters(items, { ...base, ...f }, state).map((i) => i.id);

  it('hides keyword-only items in the feed unless asked', () => {
    expect(ids({})).toEqual(['ncr-intern', 'blr-event']);
    expect(ids({ showUnverified: true })).toContain('kw');
  });
  it('splits into India and Remote and drops everything else', () => {
    expect(ids({ region: 'india' })).toEqual(['ncr-intern', 'blr-event']);
    expect(ids({ region: 'remote' })).toEqual(['remote-hack']);
    expect(ids({ region: 'remote', type: 'hackathon' })).toEqual(['remote-hack']);
    expect(ids({ region: 'india', type: 'hackathon' })).toEqual([]);
    expect(ids({ region: 'india', showUnverified: true })).not.toContain('abroad');
    expect(ids({ region: 'remote', showUnverified: true })).not.toContain('abroad');
  });
  it('saved / applied views ignore the unverified toggle', () => {
    const state = { kw: { saved: true, applied: false }, 'blr-event': { saved: false, applied: true } };
    expect(ids({ view: 'saved' }, state)).toEqual(['kw']);
    expect(ids({ view: 'applied' }, state)).toEqual(['blr-event']);
  });
});

describe('sortItems', () => {
  const items = [
    item('a', { relevance: 60, deadline: '2027-01-20', first_seen: '2026-12-13T00:00:00Z' }),
    item('b', { relevance: 90, deadline: null, first_seen: '2026-12-12T00:00:00Z' }),
    item('c', { relevance: 80, deadline: '2027-01-05', first_seen: '2026-12-14T00:00:00Z' }),
    item('kw', { relevance: 99, checked_by: 'keyword', first_seen: '2026-12-01T00:00:00Z' }),
  ];
  const order = (s: Parameters<typeof sortItems>[1]) => sortItems(items, s).map((i) => i.id);
  it('relevance puts AI-checked first', () => expect(order('relevance')).toEqual(['b', 'c', 'a', 'kw']));
  it('deadline: soonest first, none last', () => expect(order('deadline')).toEqual(['c', 'a', 'b', 'kw']));
  it('newest first', () => expect(order('newest')).toEqual(['c', 'a', 'b', 'kw']));
  it('does not mutate input', () => {
    sortItems(items, 'deadline');
    expect(items[0].id).toBe('a');
  });
});

describe('alerts', () => {
  it('only AI-checked, previously unseen ids', () => {
    const next = [item('old'), item('new1'), item('kw', { checked_by: 'keyword' })];
    expect(newlyAdded(new Set(['old']), next).map((i) => i.id)).toEqual(['new1']);
  });
  it('no alert storm on first download', () => {
    expect(newlyAdded(new Set(), [item('a'), item('b')])).toEqual([]);
  });
  it('alert text', () => {
    expect(alertText([])).toBeNull();
    expect(alertText([item('a', { title: 'VLSI Intern', org: 'Acme' })])).toEqual({
      title: 'New opportunity on DelhiOpps',
      body: 'VLSI Intern · Acme',
    });
    const t = alertText([item('a', { relevance: 50 }), item('b', { title: 'Top', relevance: 95 })]);
    expect(t?.title).toBe('2 new opportunities on DelhiOpps');
    expect(t?.body).toBe('Top · Acme and more');
  });
});

describe('whereText', () => {
  it('joins location and mode', () => {
    expect(whereText({ location: 'Noida', mode: 'onsite' })).toBe('Noida · On-site');
  });
  it('drops a mode the location already states', () => {
    expect(whereText({ location: 'Remote', mode: 'remote' })).toBe('Remote');
  });
  it('handles missing parts', () => {
    expect(whereText({ location: null, mode: 'hybrid' })).toBe('Hybrid');
    expect(whereText({ location: '  ', mode: null })).toBeNull();
  });
});

describe('sourceLabel', () => {
  it('formats known and career sources', () => {
    expect(sourceLabel('internshala')).toBe('Internshala');
    expect(sourceLabel('careers:Synopsys')).toBe('Synopsys careers');
    expect(sourceLabel('tavily')).toBe('Web search');
    expect(sourceLabel('somethingelse')).toBe('somethingelse');
  });
});
