/** The few building blocks every screen is made of. */

import { type PropsWithChildren, type ReactNode } from 'react';
import {
  ActivityIndicator,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  type TextProps,
  View,
  type ViewStyle,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Colors, MaxContentWidth, Spacing } from '@/constants/theme';
import { twoLines } from '@/lib/words';

export function Screen({ children, footer }: PropsWithChildren<{ footer?: ReactNode }>) {
  return (
    <SafeAreaView style={styles.safe} edges={['top', 'left', 'right']}>
      <ScrollView contentContainerStyle={styles.scroll} keyboardShouldPersistTaps="handled">
        <View style={styles.column}>{children}</View>
      </ScrollView>
      {footer ? <View style={styles.footer}>{footer}</View> : null}
    </SafeAreaView>
  );
}

export function Title({ children }: PropsWithChildren) {
  return (
    <Text accessibilityRole="header" style={styles.title}>
      {children}
    </Text>
  );
}

/** The name, with the word's meaning under it: wherever the name stands by itself. */
export function Name({ word }: { word?: string }) {
  return (
    <View style={styles.name}>
      <Title>Paracosm</Title>
      {word ? (
        <Text testID="the-word" style={styles.word}>
          {word}
        </Text>
      ) : null}
    </View>
  );
}

/** Two lines that have already begun a story: the first thing said, set apart, a line each. */
export function Epigraph({ children, testID }: { children?: string | null; testID?: string }) {
  if (!children) return null;
  return (
    <Text testID={testID ?? 'epigraph'} accessibilityLabel={children} style={styles.epigraph}>
      {twoLines(children)}
    </Text>
  );
}

export function Body({ style, ...props }: TextProps) {
  return <Text {...props} style={[styles.body, style]} />;
}

export function Muted({ style, ...props }: TextProps) {
  return <Text {...props} style={[styles.muted, style]} />;
}

export function Card({ children, style }: PropsWithChildren<{ style?: ViewStyle }>) {
  return <View style={[styles.card, style]}>{children}</View>;
}

type ButtonProps = {
  label: string;
  /** A smaller line under the label: what the button will cost or how likely it is. */
  detail?: string;
  onPress: () => void;
  kind?: 'accent' | 'plain';
  disabled?: boolean;
  testID?: string;
};

export function Button({ label, detail, onPress, kind = 'plain', disabled, testID }: ButtonProps) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={detail ? `${label} · ${detail}` : label}
      testID={testID}
      disabled={disabled}
      onPress={onPress}
      style={({ pressed }) => [
        styles.button,
        kind === 'accent' ? styles.accent : styles.plain,
        (pressed || disabled) && styles.pressed,
      ]}>
      <Text style={[styles.buttonText, kind === 'accent' && styles.accentText]}>{label}</Text>
      {detail ? <Text style={[styles.buttonDetail, kind === 'accent' && styles.accentText]}>{detail}</Text> : null}
    </Pressable>
  );
}

export function Busy({ label }: { label?: string }) {
  return (
    <View style={styles.busy} accessibilityRole="progressbar" accessibilityLabel={label || 'Working'}>
      <ActivityIndicator color={Colors.accent} />
      {label ? <Muted>{label}</Muted> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  scroll: { padding: Spacing.three, paddingBottom: Spacing.five, alignItems: 'center' },
  column: { width: '100%', maxWidth: MaxContentWidth, gap: Spacing.three },
  footer: {
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: Colors.line,
    backgroundColor: Colors.background,
    padding: Spacing.two,
    alignItems: 'center',
  },
  title: { color: Colors.text, fontSize: 24, fontWeight: '700' },
  name: { gap: Spacing.half },
  word: { color: Colors.muted, fontSize: 14, lineHeight: 20, fontStyle: 'italic' },
  epigraph: { color: Colors.text, fontSize: 20, lineHeight: 28, fontStyle: 'italic' },
  body: { color: Colors.text, fontSize: 16, lineHeight: 24 },
  muted: { color: Colors.muted, fontSize: 14, lineHeight: 20 },
  card: {
    backgroundColor: Colors.surface,
    borderRadius: 14,
    padding: Spacing.three,
    gap: Spacing.two,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: Colors.line,
  },
  button: {
    minHeight: 48, // a comfortable thing to hit with a thumb
    borderRadius: 12,
    paddingVertical: Spacing.two + 2,
    paddingHorizontal: Spacing.three,
    justifyContent: 'center',
  },
  plain: { backgroundColor: Colors.raised },
  accent: { backgroundColor: Colors.accent },
  pressed: { opacity: 0.6 },
  buttonText: { color: Colors.text, fontSize: 16, fontWeight: '600' },
  buttonDetail: { color: Colors.muted, fontSize: 13, lineHeight: 18, marginTop: Spacing.half },
  accentText: { color: Colors.onAccent },
  busy: { flexDirection: 'row', gap: Spacing.two, alignItems: 'center', padding: Spacing.two },
});
