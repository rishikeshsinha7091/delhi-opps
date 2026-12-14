import { StatusBar } from 'expo-status-bar';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Alert,
  AppState,
  FlatList,
  Pressable,
  RefreshControl,
  StyleSheet,
  Switch,
  Text,
  View,
} from 'react-native';
import { SafeAreaProvider, SafeAreaView } from 'react-native-safe-area-context';

import { disableAlerts, enableAlerts } from './src/alerts';
import { Chips } from './src/components/Chips';
import { ListingCard } from './src/components/ListingCard';
import { getMeta, loadListings, loadUserState, setMeta, setUserState } from './src/db';
import { applyFilters, isNewForUser, sortItems, timeAgo, todayIST } from './src/logic';
import { syncListings } from './src/sync';
import { colors } from './src/theme';
import type { Filters, Listing, RegionFilter, SortKey, TypeFilter, UserState, View as Tab } from './src/types';

const TYPE_OPTIONS: { value: TypeFilter; label: string }[] = [
  { value: 'all', label: 'All types' },
  { value: 'internship', label: 'Internships' },
  { value: 'hackathon', label: 'Hackathons' },
  { value: 'event', label: 'Events' },
];
const REGION_OPTIONS: { value: RegionFilter; label: string }[] = [
  { value: 'all', label: 'Anywhere' },
  { value: 'ncr', label: 'Delhi-NCR' },
  { value: 'remote', label: 'Remote' },
  { value: 'india', label: 'Rest of India' },
];
const SORT_OPTIONS: { value: SortKey; label: string }[] = [
  { value: 'relevance', label: 'Best match' },
  { value: 'deadline', label: 'Deadline' },
  { value: 'newest', label: 'Newest' },
];

export default function App() {
  return (
    <SafeAreaProvider>
      <StatusBar style="dark" />
      <Main />
    </SafeAreaProvider>
  );
}

function Main() {
  const [items, setItems] = useState<Listing[]>([]);
  const [userState, setUserStateMap] = useState<Record<string, UserState>>({});
  const [filters, setFilters] = useState<Filters>({
    type: 'all',
    region: 'all',
    view: 'feed',
    sort: 'relevance',
    showUnverified: false,
  });
  const [loaded, setLoaded] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [syncError, setSyncError] = useState<string | null>(null);
  const [generatedAt, setGeneratedAt] = useState<string | null>(null);
  const [previousVisit, setPreviousVisit] = useState<string | null>(null);
  const [alertsOn, setAlertsOn] = useState(false);
  const [showSettings, setShowSettings] = useState(false);
  const [, setTick] = useState(0); // re-render "x min ago" labels
  const syncing = useRef(false);

  const refresh = useCallback(async (manual: boolean) => {
    if (syncing.current) return;
    syncing.current = true;
    if (manual) setRefreshing(true);
    const result = await syncListings();
    if (result.ok) {
      setSyncError(null);
      setGeneratedAt(result.generatedAt);
      setItems(await loadListings()); // includes saved items that have since expired
    } else {
      setSyncError(result.error);
    }
    setRefreshing(false);
    syncing.current = false;
  }, []);

  // First load: show the offline copy immediately, then try to download a fresh one.
  useEffect(() => {
    (async () => {
      const [cached, state, gen, visit, alerts, unverified] = await Promise.all([
        loadListings(),
        loadUserState(),
        getMeta('generated_at'),
        getMeta('last_visit'),
        getMeta('alerts_enabled'),
        getMeta('show_unverified'),
      ]);
      setItems(cached);
      setUserStateMap(state);
      setGeneratedAt(gen);
      setPreviousVisit(visit);
      setAlertsOn(alerts === '1');
      setFilters((f) => ({ ...f, showUnverified: unverified === '1' }));
      setLoaded(true);
      refresh(false);
    })();
  }, [refresh]);

  // "New" means new since your last visit: remember when you leave the app.
  useEffect(() => {
    const sub = AppState.addEventListener('change', async (next) => {
      if (next === 'background') {
        await setMeta('last_visit', new Date().toISOString());
      } else if (next === 'active') {
        setPreviousVisit(await getMeta('last_visit'));
        setTick((t) => t + 1);
        refresh(false);
      }
    });
    return () => sub.remove();
  }, [refresh]);

  const toggle = useCallback((id: string, field: keyof UserState) => {
    setUserStateMap((prev) => {
      const cur = prev[id] ?? { saved: false, applied: false };
      const next = { ...cur, [field]: !cur[field] };
      setUserState(id, next);
      return { ...prev, [id]: next };
    });
  }, []);

  const onAlertsChange = useCallback(async (on: boolean) => {
    if (on) {
      const res = await enableAlerts();
      if (!res.ok) {
        Alert.alert('Alerts not turned on', res.reason ?? 'Something went wrong.');
        return;
      }
    } else {
      await disableAlerts();
    }
    setAlertsOn(on);
  }, []);

  const onUnverifiedChange = useCallback((on: boolean) => {
    setFilters((f) => ({ ...f, showUnverified: on }));
    setMeta('show_unverified', on ? '1' : '0');
  }, []);

  const today = todayIST();
  const visible = useMemo(
    () => sortItems(applyFilters(items, filters, userState), filters.sort),
    [items, filters, userState],
  );
  const counts = useMemo(() => {
    let saved = 0;
    let applied = 0;
    const ids = new Set(items.map((i) => i.id));
    for (const [id, s] of Object.entries(userState)) {
      if (!ids.has(id)) continue;
      if (s.saved) saved++;
      if (s.applied) applied++;
    }
    return { saved, applied };
  }, [items, userState]);
  const newCount = useMemo(
    () => items.filter((i) => i.checked_by === 'ai' && isNewForUser(i, previousVisit)).length,
    [items, previousVisit],
  );

  const tabs: { value: Tab; label: string }[] = [
    { value: 'feed', label: newCount ? `Feed · ${newCount} new` : 'Feed' },
    { value: 'saved', label: `Saved (${counts.saved})` },
    { value: 'applied', label: `Applied (${counts.applied})` },
  ];

  return (
    <SafeAreaView style={styles.root} edges={['top', 'left', 'right']}>
      <View style={styles.header}>
        <View style={{ flex: 1 }}>
          <Text style={styles.h1}>DelhiOpps</Text>
          <Text style={styles.sub}>
            Listings updated {timeAgo(generatedAt)}
            {syncError ? ' · offline copy' : ''}
          </Text>
        </View>
        <Pressable
          onPress={() => setShowSettings((s) => !s)}
          style={styles.gear}
          accessibilityRole="button"
          accessibilityLabel="Settings"
        >
          <Text style={styles.gearText}>{showSettings ? '✕' : '⚙'}</Text>
        </Pressable>
      </View>

      {syncError && (
        <Text style={styles.banner}>
          Couldn't refresh ({syncError}). Showing the copy saved on your phone. Pull down to retry.
        </Text>
      )}

      {showSettings && (
        <View style={styles.settings}>
          <View style={styles.settingRow}>
            <View style={{ flex: 1 }}>
              <Text style={styles.settingTitle}>New-listing alerts</Text>
              <Text style={styles.settingHint}>Checks a few times a day in the background.</Text>
            </View>
            <Switch value={alertsOn} onValueChange={onAlertsChange} />
          </View>
          <View style={styles.settingRow}>
            <View style={{ flex: 1 }}>
              <Text style={styles.settingTitle}>Show unverified listings</Text>
              <Text style={styles.settingHint}>Keyword matches the AI hasn't checked yet.</Text>
            </View>
            <Switch value={filters.showUnverified} onValueChange={onUnverifiedChange} />
          </View>
        </View>
      )}

      <Chips options={tabs} value={filters.view} onChange={(view) => setFilters((f) => ({ ...f, view }))} />
      <Chips options={TYPE_OPTIONS} value={filters.type} onChange={(type) => setFilters((f) => ({ ...f, type }))} />
      <Chips
        options={REGION_OPTIONS}
        value={filters.region}
        onChange={(region) => setFilters((f) => ({ ...f, region }))}
      />
      <Chips options={SORT_OPTIONS} value={filters.sort} onChange={(sort) => setFilters((f) => ({ ...f, sort }))} />

      <FlatList
        data={visible}
        keyExtractor={(i) => i.id}
        renderItem={({ item }) => (
          <ListingCard
            item={item}
            state={userState[item.id]}
            isNew={isNewForUser(item, previousVisit)}
            today={today}
            onToggle={toggle}
          />
        )}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => refresh(true)} />}
        contentContainerStyle={styles.list}
        ListEmptyComponent={
          <Text style={styles.empty}>
            {!loaded
              ? 'Loading…'
              : items.length === 0
                ? syncError
                  ? 'No saved copy yet. Connect to the internet and pull down to load listings.'
                  : 'Loading listings…'
                : filters.view === 'saved'
                  ? 'Nothing saved yet. Tap ☆ Save on a listing.'
                  : filters.view === 'applied'
                    ? 'Nothing marked as applied yet.'
                    : 'No listings match these filters.'}
          </Text>
        }
      />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.bg },
  header: { flexDirection: 'row', alignItems: 'center', paddingHorizontal: 16, paddingTop: 8, paddingBottom: 4 },
  h1: { fontSize: 24, fontWeight: '800', color: colors.text },
  sub: { fontSize: 12, color: colors.muted, marginTop: 2 },
  gear: { padding: 8 },
  gearText: { fontSize: 22, color: colors.text },
  banner: {
    backgroundColor: colors.warnBg,
    color: colors.warnText,
    fontSize: 12,
    paddingHorizontal: 16,
    paddingVertical: 6,
  },
  settings: {
    backgroundColor: colors.card,
    marginHorizontal: 12,
    marginVertical: 6,
    borderRadius: 12,
    padding: 12,
    gap: 10,
  },
  settingRow: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  settingTitle: { fontSize: 14, fontWeight: '600', color: colors.text },
  settingHint: { fontSize: 12, color: colors.muted },
  list: { paddingVertical: 6, paddingBottom: 40 },
  empty: { textAlign: 'center', color: colors.muted, marginTop: 60, paddingHorizontal: 30 },
});
