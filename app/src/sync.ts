// Download listings.json when online and store it in the offline cache.
import { FETCH_TIMEOUT_MS, LISTINGS_URL } from './config';
import { listingIds, replaceListings, setMeta } from './db';
import { newlyAdded, parseSnapshot } from './logic';
import type { Listing } from './types';

export type SyncResult =
  | { ok: true; items: Listing[]; added: Listing[]; generatedAt: string | null }
  | { ok: false; error: string };

export async function syncListings(): Promise<SyncResult> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), FETCH_TIMEOUT_MS);
  try {
    // The query string avoids stale copies from GitHub's CDN and on-device caches.
    const resp = await fetch(`${LISTINGS_URL}?t=${Date.now()}`, {
      signal: controller.signal,
      headers: { 'Cache-Control': 'no-cache' },
    });
    if (!resp.ok) return { ok: false, error: `Server answered ${resp.status}` };
    const snapshot = parseSnapshot(await resp.json());
    const before = await listingIds();
    const added = newlyAdded(before, snapshot.items);
    await replaceListings(snapshot.items);
    await setMeta('generated_at', snapshot.generated_at);
    await setMeta('synced_at', new Date().toISOString());
    return { ok: true, items: snapshot.items, added, generatedAt: snapshot.generated_at };
  } catch (e) {
    const msg = e instanceof Error ? e.message : String(e);
    return { ok: false, error: controller.signal.aborted ? 'Timed out' : msg };
  } finally {
    clearTimeout(timer);
  }
}
