/**
 * A story's own colours.
 *
 * By itself the app is quiet: ink, and lamplight for what can be tapped. Inside a story
 * it wears that story's colours, which the game sends with the story (``look``). The
 * game has already checked each set for words that can be read, and sends none when a
 * set fails: here a set is only held to being seven colours, so that nothing sent in
 * error can leave a screen unreadable or blank.
 *
 * One look is worn at a time, by everything on the screen: the story, its table and the
 * bar under them. A screen inside a story says which (``useWear``); everywhere else the
 * layout puts the quiet look back.
 */

import { createContext, type PropsWithChildren, useContext, useEffect, useMemo, useState } from 'react';
import { type ImageStyle, Platform, StyleSheet, type TextStyle, type ViewStyle } from 'react-native';

import { Colors, type Palette } from '@/constants/theme';
import type { Look } from '@/lib/api';

const COLOUR = /^#[0-9A-Fa-f]{6}$/;
/** What a mistake is written in: on a dark page, and on a light one. */
const DANGER_ON_LIGHT = '#A12D17';

function channel(colour: string, at: number): number {
  return parseInt(colour.slice(at, at + 2), 16);
}

/** One colour moved a share of the way toward another. */
export function toward(from: string, to: string, share: number): string {
  const mixed = [1, 3, 5].map((at) => Math.round(channel(from, at) + (channel(to, at) - channel(from, at)) * share));
  return `#${mixed.map((value) => value.toString(16).padStart(2, '0')).join('')}`.toUpperCase();
}

/**
 * The colours to draw in for a story's look. The quiet ones when the story has none, and
 * when what was sent is not seven colours.
 */
export function wear(look: Look | null | undefined): Palette {
  if (!look) return Colors;
  const roles = [look.ground, look.surface, look.line, look.text, look.muted, look.accent, look.on_accent];
  if (!roles.every((colour) => typeof colour === 'string' && COLOUR.test(colour))) return Colors;
  const light = Boolean(look.light);
  return {
    background: look.ground,
    surface: look.surface,
    // A little toward the words: pressed, or standing forward.
    raised: toward(look.surface, look.text, 0.08),
    line: look.line,
    text: look.text,
    muted: look.muted,
    accent: look.accent,
    onAccent: look.on_accent,
    danger: light ? DANGER_ON_LIGHT : Colors.danger,
    tile: look.surface,
    light,
  };
}

type Worn = { colours: Palette; put: (look: Look | null) => void };

const Wearing = createContext<Worn>({ colours: Colors, put: () => undefined });

/** Holds the one look that is worn, for everything under it. */
export function LookProvider({ children }: PropsWithChildren) {
  const [look, put] = useState<Look | null>(null);
  // The same colours are the same object, so nothing is drawn again for a look that was
  // only sent again.
  const same = look ? JSON.stringify(look) : '';
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const colours = useMemo(() => wear(look), [same]);
  const worn = useMemo(() => ({ colours, put }), [colours]);
  useEffect(() => {
    // In a browser the page shows past the app's own edges when it is pulled: it wears
    // the same ground, or a light story would sit in a dark frame.
    if (Platform.OS === 'web' && typeof document !== 'undefined') {
      document.body.style.backgroundColor = colours.background;
    }
  }, [colours]);
  return <Wearing.Provider value={worn}>{children}</Wearing.Provider>;
}

/** The colours everything is drawn in just now. */
export function useColours(): Palette {
  return useContext(Wearing).colours;
}

/**
 * Said by a screen inside a story: wear this story's colours. ``undefined`` while the
 * screen does not know yet, which changes nothing: moving from the story to its table
 * does not flash the quiet look in between. ``null`` is a story with no colours of its
 * own.
 */
export function useWear(look: Look | null | undefined): void {
  const { put } = useContext(Wearing);
  const same = look === undefined ? undefined : look ? JSON.stringify(look) : '';
  useEffect(() => {
    if (look !== undefined) put(look);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [same, put]);
}

/** Said by the layout wherever the app is by itself: the quiet look. */
export function useQuiet(quiet: boolean): void {
  const { put } = useContext(Wearing);
  useEffect(() => {
    if (quiet) put(null);
  }, [quiet, put]);
}

type Styles = Record<string, ViewStyle | TextStyle | ImageStyle>;

/**
 * Styles that follow the look. ``build`` is given the colours and returns the styles; the
 * hook it makes returns the same styles for the same colours, and makes them once.
 */
export function makeStyles<T extends Styles>(build: (colours: Palette) => T): () => T {
  const made = new WeakMap<Palette, T>();
  return function useStyles(): T {
    const colours = useColours();
    let styles = made.get(colours);
    if (!styles) {
      styles = StyleSheet.create(build(colours)) as T;
      made.set(colours, styles);
    }
    return styles;
  };
}
