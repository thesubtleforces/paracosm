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

import { Lantern } from '@/components/lantern';
import { Lockup } from '@/components/mark';
import { Fonts, MaxContentWidth, Spacing } from '@/constants/theme';
import { makeStyles, useColours } from '@/lib/look';
import { twoLines } from '@/lib/words';

export function Screen({ children, footer }: PropsWithChildren<{ footer?: ReactNode }>) {
  const styles = useStyles();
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
  const styles = useStyles();
  return (
    <Text accessibilityRole="header" style={styles.title}>
      {children}
    </Text>
  );
}

/**
 * The name: the mark and its lettering, with the word's meaning under it wherever the
 * name stands by itself.
 */
export function Name({ word }: { word?: string }) {
  const styles = useStyles();
  return (
    <View style={styles.name}>
      <Lockup />
      {word ? (
        <Text testID="the-word" style={styles.word}>
          {word}
        </Text>
      ) : null}
    </View>
  );
}

/** What the Game Master tells, in the book face: a scene, or what it says outside one. */
export function Told({ style, ...props }: TextProps) {
  const styles = useStyles();
  return <Text {...props} style={[styles.told, style]} />;
}

/**
 * The Game Master speaking outside a story: its face, the lantern, and its words beside
 * it in the book face. ``dim`` while it is writing and the move is not yours.
 */
export function Said({ children, testID, dim }: PropsWithChildren<{ testID?: string; dim?: boolean }>) {
  const styles = useStyles();
  return (
    <View style={styles.said}>
      <Lantern size={36} dim={dim} />
      <Told testID={testID} style={styles.saidWords}>
        {children}
      </Told>
    </View>
  );
}

/**
 * Two lines that have already begun a story, set apart, a line each. At the head of the
 * front page they are the first thing said. ``small`` is for a story's own two, under its
 * name on its card: the same face at the size of what is around them.
 */
export function Epigraph({ children, testID, small }: { children?: string | null; testID?: string; small?: boolean }) {
  const styles = useStyles();
  if (!children) return null;
  return (
    <Text
      testID={testID ?? 'epigraph'}
      accessibilityLabel={children}
      style={[styles.epigraph, small && styles.epigraphSmall]}>
      {twoLines(children)}
    </Text>
  );
}

/** A small heading over a part of a screen: it says what the things under it are. */
export function Heading({ children, testID }: PropsWithChildren<{ testID?: string }>) {
  const styles = useStyles();
  return (
    <Text testID={testID} accessibilityRole="header" style={styles.heading}>
      {children}
    </Text>
  );
}

export function Body({ style, ...props }: TextProps) {
  const styles = useStyles();
  return <Text {...props} style={[styles.body, style]} />;
}

export function Muted({ style, ...props }: TextProps) {
  const styles = useStyles();
  return <Text {...props} style={[styles.muted, style]} />;
}

export function Card({ children, style }: PropsWithChildren<{ style?: ViewStyle }>) {
  const styles = useStyles();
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
  const styles = useStyles();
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
      {detail ? <Text style={[styles.buttonDetail, kind === 'accent' && styles.accentDetail]}>{detail}</Text> : null}
    </Pressable>
  );
}

export function Busy({ label }: { label?: string }) {
  const styles = useStyles();
  const colours = useColours();
  return (
    <View style={styles.busy} accessibilityRole="progressbar" accessibilityLabel={label || 'Working'}>
      <ActivityIndicator color={colours.accent} />
      {label ? <Muted>{label}</Muted> : null}
    </View>
  );
}

const useStyles = makeStyles((colours) => ({
  safe: { flex: 1, backgroundColor: colours.background },
  scroll: { padding: Spacing.three, paddingBottom: Spacing.five, alignItems: 'center' },
  column: { width: '100%', maxWidth: MaxContentWidth, gap: Spacing.three },
  footer: {
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: colours.line,
    backgroundColor: colours.background,
    padding: Spacing.two,
    alignItems: 'center',
  },
  title: { color: colours.text, fontFamily: Fonts.bookMedium, fontSize: 27, lineHeight: 32 },
  name: { gap: Spacing.one + 2 },
  word: { color: colours.muted, fontFamily: Fonts.bookItalic, fontSize: 15, lineHeight: 20 },
  epigraph: { color: colours.text, fontFamily: Fonts.bookItalic, fontSize: 22, lineHeight: 30 },
  epigraphSmall: { fontSize: 16.5, lineHeight: 23 },
  heading: {
    color: colours.muted,
    fontFamily: Fonts.sansBold,
    fontSize: 12.5,
    lineHeight: 17,
    letterSpacing: 1.1,
    textTransform: 'uppercase',
    marginTop: Spacing.two,
  },
  told: { color: colours.text, fontFamily: Fonts.book, fontSize: 17, lineHeight: 26 },
  said: { flexDirection: 'row', gap: Spacing.two + 4, alignItems: 'flex-start' },
  saidWords: { flex: 1, paddingTop: 5 },
  body: { color: colours.text, fontFamily: Fonts.sans, fontSize: 16, lineHeight: 24 },
  muted: { color: colours.muted, fontFamily: Fonts.sans, fontSize: 14, lineHeight: 20 },
  card: {
    backgroundColor: colours.surface,
    borderRadius: 14,
    padding: Spacing.three,
    gap: Spacing.two,
    borderWidth: 1,
    borderColor: colours.line,
  },
  button: {
    minHeight: 50, // a comfortable thing to hit with a thumb
    borderRadius: 14,
    paddingVertical: Spacing.two + 2,
    paddingHorizontal: Spacing.three,
    justifyContent: 'center',
    borderWidth: 1,
  },
  plain: { backgroundColor: colours.surface, borderColor: colours.line },
  accent: { backgroundColor: colours.accent, borderColor: colours.accent },
  pressed: { opacity: 0.6 },
  buttonText: { color: colours.text, fontFamily: Fonts.sansBold, fontSize: 16, lineHeight: 22 },
  buttonDetail: { color: colours.muted, fontFamily: Fonts.sans, fontSize: 13, lineHeight: 18, marginTop: Spacing.half },
  accentText: { color: colours.onAccent },
  accentDetail: { color: colours.onAccent, opacity: 0.8 },
  busy: { flexDirection: 'row', gap: Spacing.two, alignItems: 'center', padding: Spacing.two },
}));
