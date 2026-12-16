/**
 * The mark and the name.
 *
 * The mark is "Passage": three arches of light, one inside another, each brighter. It is
 * the app's icon, the bot's picture, and the shape every picture and every face sits in.
 * The name is lettered in narrow capitals and drawn as outlines (wordmark-path.ts).
 */

import { View } from 'react-native';
import Svg, { Circle, Path, Rect } from 'react-native-svg';

import { WORDMARK } from '@/components/wordmark-path';
import { Colors } from '@/constants/theme';

type MarkProps = {
  size: number;
  /** The colour of the light. */
  light?: string;
  /** The ground it stands on. ``null`` draws the arches alone. */
  tile?: string | null;
  /** A round ground, for where a platform cuts pictures to a circle. */
  round?: boolean;
  /** Said to a screen reader. Left out, the mark is decoration and is passed over. */
  label?: string;
};

export function Mark({ size, light = Colors.accent, tile = Colors.tile, round = false, label }: MarkProps) {
  return (
    <Svg
      width={size}
      height={size}
      viewBox="0 0 120 120"
      accessible={Boolean(label)}
      accessibilityRole={label ? 'image' : undefined}
      accessibilityLabel={label}
      testID="mark">
      {tile ? round ? <Circle cx={60} cy={60} r={60} fill={tile} /> : <Rect width={120} height={120} rx={27} fill={tile} /> : null}
      <Path d="M26,94 V54 A34,34 0 0 1 94,54 V94 Z" fill={light} fillOpacity={0.16} />
      <Path d="M36,94 V58 A24,24 0 0 1 84,58 V94 Z" fill={light} fillOpacity={0.42} />
      <Path d="M46,94 V62 A14,14 0 0 1 74,62 V94 Z" fill={light} />
    </Svg>
  );
}

/** The name alone, ``height`` tall from the foot of its letters to their top. */
export function Wordmark({ height, colour = Colors.text }: { height: number; colour?: string }) {
  const tall = (height * WORDMARK.height) / 660; // the letters are 660 of the picture's units tall
  // The heading is the frame round the drawing, not the drawing: a picture told that it
  // is a heading stops being drawn as a picture in a browser.
  return (
    <View accessible accessibilityRole="header" accessibilityLabel="Paracosm" testID="wordmark">
      <Svg width={(tall * WORDMARK.width) / WORDMARK.height} height={tall} viewBox={WORDMARK.viewBox}>
        <Path d={WORDMARK.d} fill={colour} />
      </Svg>
    </View>
  );
}

/** The mark and the name together, as they stand at the head of a screen. */
export function Lockup({ size = 15, colour = Colors.text }: { size?: number; colour?: string }) {
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: Math.round(size * 0.6) }}>
      <Mark size={Math.round(size * 2.3)} />
      <Wordmark height={size} colour={colour} />
    </View>
  );
}
