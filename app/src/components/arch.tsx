/**
 * The one shape: an arch. A story's picture sits in it, on the shelf, in the passport and
 * at an ending. A story with no picture fills its arch with its own colours; an ending
 * not found yet is the arch's outline and nothing in it.
 */

import { Image, StyleSheet, View } from 'react-native';
import Svg, { Path } from 'react-native-svg';

import { Colors } from '@/constants/theme';
import type { Look } from '@/lib/api';
import { wear } from '@/lib/look';
import { usePictureSource } from '@/lib/picture';

type Props = {
  width: number;
  /** The picture's address, made whole. Empty: none. */
  uri?: string;
  look?: Look | null;
  /** An outline alone: something not found yet. */
  empty?: boolean;
  /** Said to a screen reader in place of the picture. Left out, it is decoration. */
  label?: string;
  /** How tall it stands for its width. Left out: nearly square, as in the passport. */
  rise?: number;
  /** The player's sign-in, for a picture the game keeps for them alone. */
  token?: string;
  /**
   * How much larger than the arch the picture is drawn. A face drawn in a hand-made
   * style has a margin of its own (the paper's edge, a print's border): drawn a little
   * large, the margin falls outside the arch.
   */
  zoom?: number;
  testID?: string;
};

/** How tall an arch stands for its width: a little less than square, as on the board. */
export const ARCH_RISE = 0.94;

export function Arch({
  width,
  uri,
  look,
  empty = false,
  label,
  rise = ARCH_RISE,
  token = '',
  zoom,
  testID,
}: Props) {
  // Null while a browser is still fetching a picture that is the player's own: until it
  // has, the arch holds the story's light, as it does where there is no picture.
  const source = usePictureSource(uri ?? '', token);
  const height = Math.round(width * rise);
  // A wide arch is a low one: its shoulders can be no rounder than it is tall.
  const half = Math.min(width / 2, height);
  if (empty) {
    // A dashed border does not follow a rounded corner on every platform, so the outline
    // is drawn.
    const d = `M1,${height - 1} V${half} A${width / 2 - 1},${half - 1} 0 0 1 ${width - 1},${half} V${height - 1} Z`;
    return (
      <Svg width={width} height={height} testID={testID} accessible={Boolean(label)} accessibilityLabel={label}>
        <Path d={d} fill="none" stroke={Colors.line} strokeWidth={1.5} strokeDasharray="5 5" />
      </Svg>
    );
  }
  const own = wear(look);
  const frame = { width, height, borderTopLeftRadius: half, borderTopRightRadius: half };
  return (
    <View
      style={[styles.arch, frame, { backgroundColor: look ? own.background : Colors.raised }]}
      accessible={Boolean(label)}
      accessibilityRole={label ? 'image' : undefined}
      accessibilityLabel={label}
      testID={testID}>
      {uri && source ? (
        <Image
          source={source}
          style={[styles.fill, zoom ? { transform: [{ scale: zoom }] } : null]}
          resizeMode="cover"
          accessibilityLabel=""
          testID={testID ? `${testID}-picture` : undefined}
        />
      ) : (
        // No picture: the story's own light, as the mark draws it.
        <Svg width={width} height={height} viewBox="0 0 100 94">
          <Path d="M22,94 V50 A28,28 0 0 1 78,50 V94 Z" fill={own.accent} fillOpacity={0.2} />
          <Path d="M34,94 V54 A16,16 0 0 1 66,54 V94 Z" fill={own.accent} fillOpacity={0.85} />
        </Svg>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  arch: { overflow: 'hidden' },
  fill: { width: '100%', height: '100%' },
});
