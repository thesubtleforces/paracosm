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
  testID?: string;
};

/** How tall an arch stands for its width: a little less than square, as on the board. */
export const ARCH_RISE = 0.94;

export function Arch({ width, uri, look, empty = false, label, rise = ARCH_RISE, testID }: Props) {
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
      {uri ? (
        <Image
          source={{ uri }}
          style={styles.fill}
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
