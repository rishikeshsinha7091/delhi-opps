import { Pressable, StyleSheet, Text, View } from 'react-native';

import { colors, CONTROL_FONT_SCALE } from '../theme';

interface Props<T extends string> {
  options: { value: T; label: string; badge?: number }[];
  value: T;
  onChange: (v: T) => void;
}

/** Full-width segmented switch (Feed / Saved / Applied). */
export function Segmented<T extends string>({ options, value, onChange }: Props<T>) {
  return (
    <View style={styles.track}>
      {options.map((o) => {
        const on = o.value === value;
        return (
          <Pressable
            key={o.value}
            onPress={() => onChange(o.value)}
            style={[styles.segment, on && styles.segmentOn]}
            accessibilityRole="tab"
            accessibilityState={{ selected: on }}
          >
            <Text style={[styles.label, on && styles.labelOn]} maxFontSizeMultiplier={CONTROL_FONT_SCALE} numberOfLines={1}>
              {o.label}
            </Text>
            {!!o.badge && (
              <View style={[styles.badge, on && styles.badgeOn]}>
                <Text style={[styles.badgeText, on && styles.badgeTextOn]} maxFontSizeMultiplier={CONTROL_FONT_SCALE}>
                  {o.badge}
                </Text>
              </View>
            )}
          </Pressable>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  track: {
    flexDirection: 'row',
    backgroundColor: colors.track,
    borderRadius: 12,
    padding: 3,
    marginHorizontal: 16,
  },
  segment: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 6,
    paddingVertical: 8,
    borderRadius: 10,
  },
  segmentOn: {
    backgroundColor: colors.card,
    shadowColor: '#000',
    shadowOpacity: 0.08,
    shadowRadius: 4,
    shadowOffset: { width: 0, height: 1 },
    elevation: 2,
  },
  label: { fontSize: 14, fontWeight: '500', color: colors.muted },
  labelOn: { color: colors.text, fontWeight: '700' },
  badge: {
    minWidth: 20,
    paddingHorizontal: 6,
    paddingVertical: 1,
    borderRadius: 999,
    backgroundColor: '#D5DAE3',
    alignItems: 'center',
  },
  badgeOn: { backgroundColor: colors.accent },
  badgeText: { fontSize: 11, fontWeight: '700', color: colors.muted },
  badgeTextOn: { color: '#fff' },
});
