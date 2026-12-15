import { memo } from 'react';
import { Linking, Pressable, StyleSheet, Text, View } from 'react-native';
import MaterialCommunityIcons from '@expo/vector-icons/MaterialCommunityIcons';

import { daysLeft, formatDeadline, sourceLabel, whereText } from '../logic';
import type { Listing, UserState } from '../types';
import { colors, CONTROL_FONT_SCALE, domainColor } from '../theme';

const DOMAIN_LABEL: Record<Listing['domain'], string> = {
  vlsi: 'VLSI',
  embedded: 'Embedded',
  edge_ai: 'Edge AI',
  semiconductor_other: 'Semiconductor',
};

const TYPE_LABEL: Record<Listing['type'], string> = {
  internship: 'Internship',
  hackathon: 'Hackathon',
  event: 'Event',
};

interface Props {
  item: Listing;
  state: UserState | undefined;
  isNew: boolean;
  today: string;
  onToggle: (id: string, field: keyof UserState) => void;
}

type IconName = keyof typeof MaterialCommunityIcons.glyphMap;

function Meta({ icon, text, tone }: { icon: IconName; text: string; tone?: 'danger' }) {
  const color = tone === 'danger' ? colors.danger : colors.muted;
  return (
    <View style={styles.metaRow}>
      <MaterialCommunityIcons name={icon} size={15} color={color} style={styles.metaIcon} />
      <Text style={[styles.metaText, tone === 'danger' && styles.metaDanger]} numberOfLines={2}>
        {text}
      </Text>
    </View>
  );
}

function ListingCardImpl({ item, state, isNew, today, onToggle }: Props) {
  const deadline = formatDeadline(item.deadline, today);
  const left = daysLeft(item.deadline, today);
  const urgent = left !== null && left <= 7;
  const where = whereText(item);
  const accent = domainColor[item.domain];
  const saved = !!state?.saved;
  const applied = !!state?.applied;

  return (
    <Pressable
      style={({ pressed }) => [styles.card, pressed && styles.pressed]}
      onPress={() => Linking.openURL(item.link)}
      accessibilityRole="link"
      accessibilityHint="Opens the listing in your browser"
    >
      <View style={styles.topRow}>
        <View style={[styles.dot, { backgroundColor: accent }]} />
        <Text style={[styles.kicker, { color: accent }]} maxFontSizeMultiplier={CONTROL_FONT_SCALE} numberOfLines={1}>
          {DOMAIN_LABEL[item.domain].toUpperCase()} · {TYPE_LABEL[item.type].toUpperCase()}
        </Text>
        <View style={styles.flex} />
        {item.checked_by === 'keyword' && (
          <Text style={[styles.pill, styles.unverified]} maxFontSizeMultiplier={CONTROL_FONT_SCALE}>
            Unverified
          </Text>
        )}
        {isNew && (
          <Text style={[styles.pill, styles.newPill]} maxFontSizeMultiplier={CONTROL_FONT_SCALE}>
            NEW
          </Text>
        )}
      </View>

      <Text style={styles.title} numberOfLines={3}>
        {item.title}
      </Text>
      {!!item.org && (
        <Text style={styles.org} numberOfLines={1}>
          {item.org}
        </Text>
      )}

      <View style={styles.metaBlock}>
        {!!where && <Meta icon="map-marker-outline" text={where} />}
        {!!item.stipend && <Meta icon="cash" text={item.stipend} />}
        {!!deadline && <Meta icon="clock-outline" text={deadline} tone={urgent ? 'danger' : undefined} />}
      </View>

      {!!item.summary && (
        <Text style={styles.summary} numberOfLines={2}>
          {item.summary}
        </Text>
      )}

      <View style={styles.footer}>
        <Text style={styles.source} numberOfLines={1} maxFontSizeMultiplier={CONTROL_FONT_SCALE}>
          {sourceLabel(item.source)}
        </Text>
        <Pressable
          onPress={() => onToggle(item.id, 'saved')}
          hitSlop={6}
          style={({ pressed }) => [styles.action, saved && styles.actionSaved, pressed && styles.pressed]}
          accessibilityRole="button"
          accessibilityLabel={saved ? 'Saved' : 'Save'}
          accessibilityState={{ selected: saved }}
        >
          <MaterialCommunityIcons
            name={saved ? 'bookmark' : 'bookmark-outline'}
            size={17}
            color={saved ? colors.accent : colors.muted}
          />
          <Text style={[styles.actionText, saved && { color: colors.accent }]} maxFontSizeMultiplier={CONTROL_FONT_SCALE}>
            {saved ? 'Saved' : 'Save'}
          </Text>
        </Pressable>
        <Pressable
          onPress={() => onToggle(item.id, 'applied')}
          hitSlop={6}
          style={({ pressed }) => [styles.action, applied && styles.actionApplied, pressed && styles.pressed]}
          accessibilityRole="button"
          accessibilityLabel={applied ? 'Applied' : 'Mark applied'}
          accessibilityState={{ selected: applied }}
        >
          <MaterialCommunityIcons
            name={applied ? 'check-circle' : 'check-circle-outline'}
            size={17}
            color={applied ? colors.success : colors.muted}
          />
          <Text style={[styles.actionText, applied && { color: colors.success }]} maxFontSizeMultiplier={CONTROL_FONT_SCALE}>
            {applied ? 'Applied' : 'Applied?'}
          </Text>
        </Pressable>
      </View>
    </Pressable>
  );
}

export const ListingCard = memo(ListingCardImpl);

const styles = StyleSheet.create({
  card: {
    backgroundColor: colors.card,
    borderRadius: 16,
    paddingHorizontal: 16,
    paddingTop: 14,
    paddingBottom: 10,
    marginHorizontal: 16,
    marginBottom: 12,
    shadowColor: '#0B1220',
    shadowOpacity: 0.06,
    shadowRadius: 8,
    shadowOffset: { width: 0, height: 2 },
    elevation: 1,
  },
  pressed: { opacity: 0.75 },
  flex: { flex: 1 },
  topRow: { flexDirection: 'row', alignItems: 'center', gap: 6, marginBottom: 8 },
  dot: { width: 7, height: 7, borderRadius: 4 },
  kicker: { fontSize: 11, fontWeight: '700', letterSpacing: 0.6, flexShrink: 1 },
  pill: {
    fontSize: 10,
    fontWeight: '800',
    letterSpacing: 0.4,
    paddingHorizontal: 7,
    paddingVertical: 2,
    borderRadius: 999,
    overflow: 'hidden',
  },
  newPill: { backgroundColor: colors.accent, color: '#fff' },
  unverified: { backgroundColor: colors.warnBg, color: colors.warnText },
  title: { fontSize: 17, lineHeight: 23, fontWeight: '700', color: colors.text },
  org: { fontSize: 14, color: colors.muted, marginTop: 2, fontWeight: '500' },
  metaBlock: { marginTop: 10, gap: 4 },
  metaRow: { flexDirection: 'row', alignItems: 'flex-start' },
  metaIcon: { marginTop: 2, marginRight: 6 },
  metaText: { flex: 1, fontSize: 13, lineHeight: 19, color: colors.text },
  metaDanger: { color: colors.danger, fontWeight: '600' },
  summary: { fontSize: 13, lineHeight: 19, color: colors.muted, marginTop: 8 },
  footer: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    marginTop: 12,
    paddingTop: 8,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: colors.border,
  },
  source: { flex: 1, fontSize: 12, color: colors.faint },
  action: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
    paddingHorizontal: 10,
    paddingVertical: 6,
    borderRadius: 999,
  },
  actionSaved: { backgroundColor: colors.accentSoft },
  actionApplied: { backgroundColor: colors.successSoft },
  actionText: { fontSize: 13, fontWeight: '600', color: colors.muted },
});
