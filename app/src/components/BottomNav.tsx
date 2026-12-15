import { Pressable, StyleSheet, Text, View } from 'react-native';
import MaterialCommunityIcons from '@expo/vector-icons/MaterialCommunityIcons';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { colors, CONTROL_FONT_SCALE } from '../theme';

type IconName = keyof typeof MaterialCommunityIcons.glyphMap;

interface Props<T extends string> {
  options: { value: T; label: string; icon: IconName; iconOn: IconName; badge?: number }[];
  value: T;
  onChange: (v: T) => void;
}

/** Bottom navigation bar (Feed / Saved / Applied). */
export function BottomNav<T extends string>({ options, value, onChange }: Props<T>) {
  const insets = useSafeAreaInsets();
  return (
    <View style={[styles.bar, { paddingBottom: 6 + insets.bottom }]}>
      {options.map((o) => {
        const on = o.value === value;
        const color = on ? colors.accent : colors.muted;
        return (
          <Pressable
            key={o.value}
            onPress={() => onChange(o.value)}
            style={styles.item}
            accessibilityRole="tab"
            accessibilityState={{ selected: on }}
            accessibilityLabel={o.badge ? `${o.label}, ${o.badge}` : o.label}
          >
            <View style={[styles.iconWrap, on && styles.iconWrapOn]}>
              <MaterialCommunityIcons name={on ? o.iconOn : o.icon} size={22} color={color} />
              {!!o.badge && (
                <View style={styles.badge}>
                  <Text style={styles.badgeText} maxFontSizeMultiplier={1}>
                    {o.badge > 99 ? '99+' : o.badge}
                  </Text>
                </View>
              )}
            </View>
            <Text style={[styles.label, { color }, on && styles.labelOn]} maxFontSizeMultiplier={CONTROL_FONT_SCALE}>
              {o.label}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  bar: {
    flexDirection: 'row',
    backgroundColor: colors.card,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: colors.border,
    paddingTop: 6,
  },
  item: { flex: 1, alignItems: 'center', gap: 2 },
  iconWrap: { paddingHorizontal: 18, paddingVertical: 4, borderRadius: 999 },
  iconWrapOn: { backgroundColor: colors.accentSoft },
  label: { fontSize: 12, fontWeight: '500' },
  labelOn: { fontWeight: '700' },
  badge: {
    position: 'absolute',
    top: -2,
    right: 6,
    minWidth: 18,
    height: 18,
    paddingHorizontal: 4,
    borderRadius: 9,
    backgroundColor: colors.danger,
    alignItems: 'center',
    justifyContent: 'center',
    borderWidth: 2,
    borderColor: colors.card,
  },
  badgeText: { fontSize: 10, fontWeight: '800', color: '#fff' },
});
