/**
 * The controls of a world being stepped into: a stick to walk with, a stick to look with,
 * and buttons that are held. A scene plays in a browser, and the ones a thumb uses are
 * there (walk-pads.web.tsx). These are their plain stand-ins, for where there is no
 * browser: a phone's own build never shows a scene, and the screen's tests press these.
 */

import { Pressable, StyleSheet, Text, View } from 'react-native';

import { Colors, Fonts, Spacing } from '@/constants/theme';

export type StickProps = {
  id: string;
  label: string;
  /** How far the thumb is from the stick's middle, in pixels; (0, 0) when it lets go. */
  onMove: (dx: number, dy: number) => void;
};

export type HoldProps = {
  id: string;
  label: string;
  lit?: boolean;
  onDown: () => void;
  onUp: () => void;
};

const FAR = 40;
const ENDS: [string, string, number, number][] = [
  ['up', '▲', 0, -FAR],
  ['left', '◀', -FAR, 0],
  ['down', '▼', 0, FAR],
  ['right', '▶', FAR, 0],
];

export function Stick({ id, label, onMove }: StickProps) {
  return (
    <View style={styles.stick} accessibilityLabel={label}>
      {ENDS.map(([name, sign, dx, dy]) => (
        <Pressable
          key={name}
          testID={`${id}-${name}`}
          accessibilityRole="button"
          accessibilityLabel={`${label} ${name}`}
          onPressIn={() => onMove(dx, dy)}
          onPressOut={() => onMove(0, 0)}
          style={styles.end}>
          <Text style={styles.sign}>{sign}</Text>
        </Pressable>
      ))}
    </View>
  );
}

export function Hold({ id, label, lit, onDown, onUp }: HoldProps) {
  return (
    <Pressable
      testID={id}
      accessibilityRole="button"
      accessibilityLabel={label}
      onPressIn={onDown}
      onPressOut={onUp}
      style={[styles.hold, lit && styles.lit]}>
      <Text style={[styles.holdText, lit && styles.litText]}>{label}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  stick: { flexDirection: 'row', gap: Spacing.one },
  end: {
    width: 44,
    height: 44,
    borderRadius: 12,
    backgroundColor: 'rgba(18,20,27,0.72)',
    alignItems: 'center',
    justifyContent: 'center',
  },
  sign: { color: Colors.text, fontFamily: Fonts.sans, fontSize: 18 },
  hold: {
    minHeight: 44,
    paddingVertical: Spacing.two,
    paddingHorizontal: Spacing.three,
    borderRadius: 12,
    backgroundColor: 'rgba(18,20,27,0.72)',
    justifyContent: 'center',
  },
  lit: { backgroundColor: Colors.accent },
  holdText: { color: Colors.text, fontSize: 15, fontFamily: Fonts.sansBold },
  litText: { color: Colors.onAccent },
});
