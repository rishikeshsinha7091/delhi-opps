// Offline cache in SQLite: the last downloaded listings, the user's saved/applied
// marks, and small bits of state (last sync, last visit, settings).
import * as SQLite from 'expo-sqlite';

import type { Listing, UserState } from './types';

let dbPromise: Promise<SQLite.SQLiteDatabase> | null = null;

export function getDb(): Promise<SQLite.SQLiteDatabase> {
  if (!dbPromise) {
    dbPromise = (async () => {
      const db = await SQLite.openDatabaseAsync('delhiopps.db');
      await db.execAsync(`
        PRAGMA journal_mode = WAL;
        CREATE TABLE IF NOT EXISTS listings (id TEXT PRIMARY KEY NOT NULL, data TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS user_state (
          id TEXT PRIMARY KEY NOT NULL,
          saved INTEGER NOT NULL DEFAULT 0,
          applied INTEGER NOT NULL DEFAULT 0,
          updated_at TEXT
        );
        CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY NOT NULL, value TEXT);
      `);
      return db;
    })();
  }
  return dbPromise;
}

// ----- listings -----

export async function loadListings(): Promise<Listing[]> {
  const db = await getDb();
  const rows = await db.getAllAsync<{ data: string }>('SELECT data FROM listings');
  return rows.map((r) => JSON.parse(r.data) as Listing);
}

export async function listingIds(): Promise<Set<string>> {
  const db = await getDb();
  const rows = await db.getAllAsync<{ id: string }>('SELECT id FROM listings');
  return new Set(rows.map((r) => r.id));
}

/**
 * Replace the cached listings with a fresh snapshot. Saved/applied marks live in a
 * separate table, so they survive; a saved item that has since expired is kept
 * (in the listings table) so it doesn't silently vanish from the Saved tab.
 */
export async function replaceListings(items: Listing[]): Promise<void> {
  const db = await getDb();
  await db.withTransactionAsync(async () => {
    const keep = await db.getAllAsync<{ data: string }>(
      `SELECT l.data FROM listings l JOIN user_state u ON u.id = l.id
       WHERE u.saved = 1 OR u.applied = 1`,
    );
    await db.runAsync('DELETE FROM listings');
    const fresh = new Set(items.map((i) => i.id));
    for (const row of keep) {
      const old = JSON.parse(row.data) as Listing;
      if (!fresh.has(old.id)) {
        await db.runAsync('INSERT INTO listings (id, data) VALUES (?, ?)', old.id, row.data);
      }
    }
    for (const item of items) {
      await db.runAsync('INSERT OR REPLACE INTO listings (id, data) VALUES (?, ?)', item.id, JSON.stringify(item));
    }
  });
}

// ----- saved / applied -----

export async function loadUserState(): Promise<Record<string, UserState>> {
  const db = await getDb();
  const rows = await db.getAllAsync<{ id: string; saved: number; applied: number }>(
    'SELECT id, saved, applied FROM user_state',
  );
  const out: Record<string, UserState> = {};
  for (const r of rows) out[r.id] = { saved: !!r.saved, applied: !!r.applied };
  return out;
}

export async function setUserState(id: string, state: UserState): Promise<void> {
  const db = await getDb();
  await db.runAsync(
    `INSERT INTO user_state (id, saved, applied, updated_at) VALUES (?, ?, ?, ?)
     ON CONFLICT(id) DO UPDATE SET saved = excluded.saved, applied = excluded.applied,
                                   updated_at = excluded.updated_at`,
    id,
    state.saved ? 1 : 0,
    state.applied ? 1 : 0,
    new Date().toISOString(),
  );
}

// ----- small key/value state -----

export type MetaKey = 'generated_at' | 'synced_at' | 'last_visit' | 'alerts_enabled' | 'show_unverified';

export async function getMeta(key: MetaKey): Promise<string | null> {
  const db = await getDb();
  const row = await db.getFirstAsync<{ value: string | null }>('SELECT value FROM meta WHERE key = ?', key);
  return row?.value ?? null;
}

export async function setMeta(key: MetaKey, value: string | null): Promise<void> {
  const db = await getDb();
  await db.runAsync(
    'INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value',
    key,
    value,
  );
}
