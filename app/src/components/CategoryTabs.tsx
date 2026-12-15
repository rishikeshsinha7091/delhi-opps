import { Pressable, StyleSheet, Text, View } from 'react-native';
import MaterialCommunityIcons from '@expo/vector-icons/MaterialCommunityIcons';

import { colors, CONTROL_FONT_SCALE } from '../theme';

type IconName = keyof typeof MaterialCommunityIcons.glyphMap;

interface Props<T extends string> {
  options: { value: T; label: string; icon: IconName; count: number }[];
  value: T;
  onChange: (v: T) => void;
}

/** Two big top tabs (India / Remote) with an underline on the active one. */
export function CategoryTabs<T extends string>({ options, value, onChange }: Props<T>) {
  return (
    <View style={styles.row}>
      {options.map((o) => {
        const on = o.value === value;
        const color = on ? colors.accent : colors.muted;
        return (
          <Pressable
            key={o.value}
            onPress={() => onChange(o.value)}
            style={styles.tab}
            accessibilityRole="tab"
            accessibilityState={{ selected: on }}
            accessibilityLabel={`${o.label}, ${o.count} listings`}
          >
            <View style={styles.inner}>
              <MaterialCommunityIcons name={o.icon} size={19} color={color} />
              <Text style={[styles.label, { color }, on && styles.labelOn]} maxFontSizeMultiplier={CONTROL_FONT_SCALE}>
                {o.label}
              </Text>
              <Text style={[styles.count, on && styles.countOn]} maxFontSizeMultiplier={CONTROL_FONT_SCALE}>
                {o.count}
              </Text>
            </View>
            <View style={[styles.underline, on && styles.underlineOn]} />
          </Pressable>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    marginHorizontal: 16,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  tab: { flex: 1, alignItems: 'center' },
  inner: { flexDirection: 'row', alignItems: 'center', gap: 6, paddingVertical: 10 },
  label: { fontSize: 16, fontWeight: '600' },
  labelOn: { fontWeight: '800' },
  count: {
    fontSize: 12,
    fontWeight: '700',
    color: colors.muted,
    backgroundColor: colors.track,
    paddingHorizontal: 7,
    paddingVertical: 1,
    borderRadius: 999,
    overflow: 'hidden',
  },
  countOn: { color: '#fff', backgroundColor: colors.accent },
  underline: { height: 3, alignSelf: 'stretch', marginHorizontal: 24, borderRadius: 2 },
  underlineOn: { backgroundColor: colors.accent },
});
