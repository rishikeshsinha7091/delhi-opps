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
import MaterialCommunityIcons from '@expo/vector-icons/MaterialCommunityIcons';
import { SafeAreaProvider, SafeAreaView } from 'react-native-safe-area-context';

import { disableAlerts, enableAlerts } from './src/alerts';
import { Chips } from './src/components/Chips';
import { BottomNav } from './src/components/BottomNav';
import { CategoryTabs } from './src/components/CategoryTabs';
import { Sheet, SheetSection } from './src/components/Sheet';
import { ListingCard } from './src/components/ListingCard';
import { getMeta, loadListings, loadUserState, setMeta, setUserState } from './src/db';
import { applyFilters, isNewForUser, regionOf, sortItems, timeAgo, todayIST } from './src/logic';
import { syncListings } from './src/sync';
import { colors, CONTROL_FONT_SCALE } from './src/theme';
import type { Filters, Listing, RegionFilter, SortKey, TypeFilter, UserState, View as Tab } from './src/types';

const TYPE_OPTIONS: { value: TypeFilter; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'internship', label: 'Internships' },
  { value: 'hackathon', label: 'Hackathons' },
  { value: 'event', label: 'Events' },
];
const SORT_OPTIONS: { value: SortKey; label: string }[] = [
  { value: 'relevance', label: 'Best match' },
  { value: 'deadline', label: 'Deadline soonest' },
  { value: 'newest', label: 'Newest first' },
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
    region: 'india',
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
  const [sheet, setSheet] = useState<'filters' | 'settings' | null>(null);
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
  // Badges: everything saved / applied / new across both categories
  // (listings outside India that aren't remote are ignored everywhere).
  const counts = useMemo(() => {
    let saved = 0;
    let applied = 0;
    let fresh = 0;
    for (const i of items) {
      if (!regionOf(i)) continue;
      const s = userState[i.id];
      if (s?.saved) saved++;
      if (s?.applied) applied++;
      if (i.checked_by === 'ai' && isNewForUser(i, previousVisit)) fresh++;
    }
    return { saved, applied, fresh };
  }, [items, userState, previousVisit]);
  // How many listings each category tab would show with the current view and type.
  const regionCounts = useMemo(
    () => ({
      india: applyFilters(items, { ...filters, region: 'india' }, userState).length,
      remote: applyFilters(items, { ...filters, region: 'remote' }, userState).length,
    }),
    [items, filters, userState],
  );

  const sortLabel = SORT_OPTIONS.find((o) => o.value === filters.sort)?.label;
  const sorted = filters.sort !== 'relevance';
  const emptyText = !loaded
    ? 'Loading…'
    : items.length === 0
      ? syncError
        ? 'No saved copy yet. Connect to the internet and pull down to load listings.'
        : 'Loading listings…'
      : filters.view === 'saved'
        ? `No saved ${filters.region === 'remote' ? 'remote' : 'India'} listings. Tap Save on a listing to keep it here.`
        : filters.view === 'applied'
          ? `Nothing in ${filters.region === 'remote' ? 'Remote' : 'India'} marked as applied yet.`
          : filters.type !== 'all'
            ? 'Nothing of this type here right now. Try All.'
            : `No ${filters.region === 'remote' ? 'remote' : 'India'} listings right now.`;

  return (
    <SafeAreaView style={styles.root} edges={['top', 'left', 'right']}>
      <View style={styles.top}>
        <View style={styles.header}>
          <View style={styles.flex}>
            <Text style={styles.h1} maxFontSizeMultiplier={CONTROL_FONT_SCALE}>
              DelhiOpps
            </Text>
            <Text style={styles.sub} maxFontSizeMultiplier={CONTROL_FONT_SCALE} numberOfLines={1}>
              Updated {timeAgo(generatedAt)}
            </Text>
          </View>
          <IconButton icon="sort-variant" label="Sort" dot={sorted} onPress={() => setSheet('filters')} />
          <IconButton icon="cog-outline" label="Settings" onPress={() => setSheet('settings')} />
        </View>

        {syncError && (
          <View style={styles.banner}>
            <MaterialCommunityIcons name="cloud-off-outline" size={16} color={colors.warnText} />
            <Text style={styles.bannerText} maxFontSizeMultiplier={CONTROL_FONT_SCALE}>
              Offline: showing your saved copy. Pull down to retry.
            </Text>
          </View>
        )}

        <CategoryTabs
          options={[
            { value: 'india', label: 'India', icon: 'map-marker-radius', count: regionCounts.india },
            { value: 'remote', label: 'Remote', icon: 'laptop', count: regionCounts.remote },
          ]}
          value={filters.region}
          onChange={(region: RegionFilter) => setFilters((f) => ({ ...f, region }))}
        />
        <View style={styles.gap} />
        <Chips options={TYPE_OPTIONS} value={filters.type} onChange={(type) => setFilters((f) => ({ ...f, type }))} />

        {sorted && (
          <View style={styles.activeRow}>
            <Text style={styles.activeText} maxFontSizeMultiplier={CONTROL_FONT_SCALE} numberOfLines={1}>
              Sorted by {sortLabel?.toLowerCase()}
            </Text>
            <Pressable onPress={() => setFilters((f) => ({ ...f, sort: 'relevance' }))} hitSlop={8} accessibilityRole="button">
              <Text style={styles.clear} maxFontSizeMultiplier={CONTROL_FONT_SCALE}>
                Reset
              </Text>
            </Pressable>
          </View>
        )}
      </View>

      <FlatList
        style={styles.flex}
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
        refreshControl={
          <RefreshControl refreshing={refreshing} onRefresh={() => refresh(true)} colors={[colors.accent]} />
        }
        contentContainerStyle={styles.list}
        ListEmptyComponent={<Text style={styles.empty}>{emptyText}</Text>}
      />

      <BottomNav
        options={[
          { value: 'feed', label: 'Feed', icon: 'home-variant-outline', iconOn: 'home-variant', badge: counts.fresh },
          { value: 'saved', label: 'Saved', icon: 'bookmark-outline', iconOn: 'bookmark', badge: counts.saved },
          { value: 'applied', label: 'Applied', icon: 'check-circle-outline', iconOn: 'check-circle', badge: counts.applied },
        ]}
        value={filters.view}
        onChange={(view: Tab) => setFilters((f) => ({ ...f, view }))}
      />

      <Sheet visible={sheet === 'filters'} title="Sort by" onClose={() => setSheet(null)}>
        <SheetSection label="ORDER">
          <Chips
            layout="wrap"
            options={SORT_OPTIONS}
            value={filters.sort}
            onChange={(sort) => {
              setFilters((f) => ({ ...f, sort }));
              setSheet(null);
            }}
          />
        </SheetSection>
      </Sheet>

      <Sheet visible={sheet === 'settings'} title="Settings" onClose={() => setSheet(null)}>
        <SettingRow
          title="New-listing alerts"
          hint="Checks a few times a day in the background and notifies you."
          value={alertsOn}
          onChange={onAlertsChange}
        />
        <SettingRow
          title="Show unverified listings"
          hint="Keyword matches the AI hasn't checked yet."
          value={filters.showUnverified}
          onChange={onUnverifiedChange}
        />
      </Sheet>
    </SafeAreaView>
  );
}

function IconButton({
  icon,
  label,
  dot,
  onPress,
}: {
  icon: keyof typeof MaterialCommunityIcons.glyphMap;
  label: string;
  dot?: boolean;
  onPress: () => void;
}) {
  return (
    <Pressable
      onPress={onPress}
      style={({ pressed }) => [styles.iconBtn, pressed && { opacity: 0.6 }]}
      accessibilityRole="button"
      accessibilityLabel={label}
      hitSlop={4}
    >
      <MaterialCommunityIcons name={icon} size={22} color={colors.text} />
      {dot && <View style={styles.iconDot} />}
    </Pressable>
  );
}

function SettingRow({
  title,
  hint,
  value,
  onChange,
}: {
  title: string;
  hint: string;
  value: boolean;
  onChange: (v: boolean) => void;
}) {
  return (
    <View style={styles.settingRow}>
      <View style={styles.flex}>
        <Text style={styles.settingTitle}>{title}</Text>
        <Text style={styles.settingHint}>{hint}</Text>
      </View>
      <Switch value={value} onValueChange={onChange} trackColor={{ true: colors.accent }} />
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.bg },
  flex: { flex: 1 },
  top: { flexShrink: 0, paddingBottom: 10 },
  header: { flexDirection: 'row', alignItems: 'center', gap: 4, paddingLeft: 20, paddingRight: 12, paddingTop: 8, paddingBottom: 12 },
  h1: { fontSize: 28, fontWeight: '800', color: colors.text, letterSpacing: -0.5 },
  sub: { fontSize: 13, color: colors.muted, marginTop: 1 },
  iconBtn: {
    width: 42,
    height: 42,
    borderRadius: 21,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: colors.card,
    borderWidth: 1,
    borderColor: colors.border,
  },
  iconDot: {
    position: 'absolute',
    top: 8,
    right: 9,
    width: 8,
    height: 8,
    borderRadius: 4,
    backgroundColor: colors.accent,
    borderWidth: 1.5,
    borderColor: colors.card,
  },
  banner: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    backgroundColor: colors.warnBg,
    marginHorizontal: 16,
    marginBottom: 10,
    paddingHorizontal: 12,
    paddingVertical: 8,
    borderRadius: 10,
  },
  bannerText: { flex: 1, fontSize: 12, color: colors.warnText },
  gap: { height: 10 },
  activeRow: { flexDirection: 'row', alignItems: 'center', paddingHorizontal: 20, paddingTop: 10, gap: 12 },
  activeText: { flex: 1, fontSize: 12, color: colors.muted },
  clear: { fontSize: 12, fontWeight: '700', color: colors.accent },
  list: { paddingTop: 4, paddingBottom: 16 },
  empty: { textAlign: 'center', color: colors.muted, marginTop: 60, paddingHorizontal: 30, lineHeight: 20 },
  settingRow: { flexDirection: 'row', alignItems: 'center', gap: 12, paddingVertical: 10 },
  settingTitle: { fontSize: 15, fontWeight: '600', color: colors.text },
  settingHint: { fontSize: 12, color: colors.muted, marginTop: 2 },
});
