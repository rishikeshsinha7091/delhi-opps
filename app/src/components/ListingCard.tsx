import { memo } from 'react';
import { Linking, Pressable, StyleSheet, Text, View } from 'react-native';

import { daysLeft, formatDeadline } from '../logic';
import type { Listing, UserState } from '../types';
import { colors } from '../theme';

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

function ListingCardImpl({ item, state, isNew, today, onToggle }: Props) {
  const deadline = formatDeadline(item.deadline, today);
  const left = daysLeft(item.deadline, today);
  const urgent = left !== null && left <= 7;
  const where = [item.location, item.mode].filter(Boolean).join(' · ');

  return (
    <Pressable
      style={({ pressed }) => [styles.card, pressed && styles.pressed]}
      onPress={() => Linking.openURL(item.link)}
      accessibilityRole="link"
      accessibilityHint="Opens the listing in your browser"
    >
      <View style={styles.tags}>
        {isNew && <Text style={[styles.tag, styles.newTag]}>NEW</Text>}
        <Text style={[styles.tag, styles.typeTag]}>{TYPE_LABEL[item.type]}</Text>
        <Text style={[styles.tag, styles.domainTag]}>{DOMAIN_LABEL[item.domain]}</Text>
        {item.checked_by === 'keyword' && (
          <Text style={[styles.tag, styles.unverifiedTag]}>Unverified</Text>
        )}
      </View>

      <Text style={styles.title}>{item.title}</Text>
      {!!item.org && <Text style={styles.org}>{item.org}</Text>}
      {!!where && <Text style={styles.meta}>{where}</Text>}
      {!!item.stipend && <Text style={styles.meta}>💰 {item.stipend}</Text>}
      {!!deadline && (
        <Text style={[styles.meta, urgent && styles.urgent]}>⏰ {deadline}</Text>
      )}
      {!!item.summary && (
        <Text style={styles.summary} numberOfLines={3}>
          {item.summary}
        </Text>
      )}

      <View style={styles.actions}>
        <Pressable
          onPress={() => onToggle(item.id, 'saved')}
          style={[styles.btn, state?.saved && styles.btnOn]}
          accessibilityRole="button"
          accessibilityState={{ selected: !!state?.saved }}
        >
          <Text style={[styles.btnText, state?.saved && styles.btnTextOn]}>
            {state?.saved ? '★ Saved' : '☆ Save'}
          </Text>
        </Pressable>
        <Pressable
          onPress={() => onToggle(item.id, 'applied')}
          style={[styles.btn, state?.applied && styles.btnOn]}
          accessibilityRole="button"
          accessibilityState={{ selected: !!state?.applied }}
        >
          <Text style={[styles.btnText, state?.applied && styles.btnTextOn]}>
            {state?.applied ? '✓ Applied' : 'Mark applied'}
          </Text>
        </Pressable>
        <Text style={styles.source}>via {item.source}</Text>
      </View>
    </Pressable>
  );
}

export const ListingCard = memo(ListingCardImpl);

const styles = StyleSheet.create({
  card: {
    backgroundColor: colors.card,
    borderRadius: 12,
    padding: 14,
    marginHorizontal: 12,
    marginVertical: 6,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
  },
  pressed: { opacity: 0.85 },
  tags: { flexDirection: 'row', flexWrap: 'wrap', gap: 6, marginBottom: 6 },
  tag: {
    fontSize: 11,
    fontWeight: '600',
    paddingHorizontal: 7,
    paddingVertical: 2,
    borderRadius: 6,
    overflow: 'hidden',
  },
  newTag: { backgroundColor: colors.accent, color: '#fff' },
  typeTag: { backgroundColor: colors.chip, color: colors.text },
  domainTag: { backgroundColor: colors.domain, color: colors.domainText },
  unverifiedTag: { backgroundColor: colors.warnBg, color: colors.warnText },
  title: { fontSize: 16, fontWeight: '700', color: colors.text },
  org: { fontSize: 14, color: colors.text, marginTop: 2 },
  meta: { fontSize: 13, color: colors.muted, marginTop: 3 },
  urgent: { color: colors.danger, fontWeight: '600' },
  summary: { fontSize: 13, color: colors.text, marginTop: 6, lineHeight: 18 },
  actions: { flexDirection: 'row', alignItems: 'center', gap: 8, marginTop: 10 },
  btn: {
    paddingHorizontal: 10,
    paddingVertical: 6,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: colors.border,
  },
  btnOn: { backgroundColor: colors.accent, borderColor: colors.accent },
  btnText: { fontSize: 13, color: colors.text },
  btnTextOn: { color: '#fff', fontWeight: '600' },
  source: { marginLeft: 'auto', fontSize: 11, color: colors.muted },
});
