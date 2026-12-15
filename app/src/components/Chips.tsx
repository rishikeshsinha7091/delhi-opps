import { Pressable, ScrollView, StyleSheet, Text } from 'react-native';

import { colors, CONTROL_FONT_SCALE } from '../theme';

interface Props<T extends string> {
  options: { value: T; label: string }[];
  value: T;
  onChange: (v: T) => void;
  /** 'scroll' = one swipeable row; 'wrap' = wraps onto several lines (for sheets). */
  layout?: 'scroll' | 'wrap';
}

export function Chips<T extends string>({ options, value, onChange, layout = 'scroll' }: Props<T>) {
  const chips = options.map((o) => {
    const on = o.value === value;
    return (
      <Pressable
        key={o.value}
        onPress={() => onChange(o.value)}
        style={({ pressed }) => [styles.chip, on && styles.chipOn, pressed && styles.pressed]}
        accessibilityRole="button"
        accessibilityState={{ selected: on }}
      >
        <Text style={[styles.text, on && styles.textOn]} maxFontSizeMultiplier={CONTROL_FONT_SCALE} numberOfLines={1}>
          {o.label}
        </Text>
      </Pressable>
    );
  });

  if (layout === 'wrap') return <>{chips}</>;
  return (
    // flexGrow/flexShrink 0: never let the list below squash this row.
    <ScrollView
      horizontal
      showsHorizontalScrollIndicator={false}
      style={styles.scroll}
      contentContainerStyle={styles.row}
    >
      {chips}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  scroll: { flexGrow: 0, flexShrink: 0 },
  row: { paddingHorizontal: 16, gap: 8, alignItems: 'center' },
  chip: {
    paddingHorizontal: 14,
    paddingVertical: 7,
    borderRadius: 999,
    backgroundColor: colors.card,
    borderWidth: 1,
    borderColor: colors.border,
  },
  chipOn: { backgroundColor: colors.text, borderColor: colors.text },
  pressed: { opacity: 0.7 },
  text: { fontSize: 13, fontWeight: '500', color: colors.text },
  textOn: { color: '#fff', fontWeight: '600' },
});
