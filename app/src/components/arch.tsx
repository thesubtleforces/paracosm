/**
 * The one shape: an arch. A story's picture sits in it, on the shelf, in the passport and
 * at an ending. A story with no picture fills its arch with its own colours; an ending
 * not found yet is the arch's outline and nothing in it.
 */

import { useRef } from 'react';
import { Animated, Image, type ImageSourcePropType, Platform, StyleSheet, View } from 'react-native';
import Svg, { Path } from 'react-native-svg';

import { Colors } from '@/constants/theme';
import type { Look } from '@/lib/api';
import { wear } from '@/lib/look';
import { useLessMotion } from '@/lib/motion';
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
   * large, the margin falls outside the arch. Left out, a picture that is not a face is
   * drawn with the bleed every picture has (`BLEED`).
   */
  zoom?: number;
  /**
   * Set where the picture is someone's face. A face is drawn square, and an arch is
   * rounded at the top, which is where a head is: fitted to the middle of its arch, a
   * face lost the crown of its head to the curve. A face is hung from the top of its
   * arch instead, so that whatever is cut away is at its sides and below the shoulders.
   */
  face?: boolean;
  /**
   * Set where the arch stands before its picture does: over a scene whose picture is
   * still being made. The arch holds the story's light until the picture has loaded, and
   * the picture then comes up through it; at once, where the device asks for less
   * movement. A picture that never loads leaves the light.
   */
  rises?: boolean;
  testID?: string;
};

/** How tall an arch stands for its width: a little less than square, as on the board. */
export const ARCH_RISE = 0.94;

/** How long a picture takes to come up in an arch that stood waiting for it. */
export const RISE_MS = 500;

/**
 * The bleed: how much larger than its frame a picture is drawn, so that its own outer
 * edge always falls outside. A picture is asked for painted to its edges and does not
 * always come back so: a print keeps a thin border, a wash stops short of a corner, and
 * in a frame cut exactly to the picture that showed as a gap in the margin (the owner's
 * first play-through, and their word for the cure, 24 December 2026). About four
 * hundredths of the picture is let go at each side.
 */
export const BLEED = 1.08;

/**
 * How much of a face's own height is let go above it: a sliver, so that the edge of the
 * paper it is drawn on does not show as a line across the top of its arch.
 */
export const FACE_TOP = 0.02;

/**
 * Where a square face is hung in its arch: wide enough to cover it (and larger by
 * `zoom`), centred from side to side, and from the top, less that sliver.
 */
export function hung(width: number, height: number, zoom = 1) {
  const side = Math.max(width, height) * zoom;
  return { width: side, height: side, left: (width - side) / 2, top: -side * FACE_TOP };
}

type RisingProps = { source: ImageSourcePropType; zoom: number; testID?: string };

/** A picture that comes up over the light already in its arch, once it has loaded. */
function Rising({ source, zoom, testID }: RisingProps) {
  const less = useLessMotion();
  const shown = useRef(new Animated.Value(0)).current;
  return (
    <Animated.Image
      source={source}
      style={[StyleSheet.absoluteFill, styles.fill, { opacity: shown }, { transform: [{ scale: zoom }] }]}
      resizeMode="cover"
      accessibilityLabel=""
      testID={testID}
      onLoad={() => {
        if (less) shown.setValue(1);
        else {
          Animated.timing(shown, {
            toValue: 1,
            duration: RISE_MS,
            useNativeDriver: Platform.OS !== 'web', // a browser has no native driver to hand it to
          }).start();
        }
      }}
    />
  );
}

export function Arch({
  width,
  uri,
  look,
  empty = false,
  label,
  rise = ARCH_RISE,
  token = '',
  zoom,
  face = false,
  rises = false,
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
  // An arch that waits for its picture stands on the page itself, where the page's own
  // colour would leave no arch to see: it is a shade off the page, so that its shape is
  // there before the picture is.
  const ground = !look ? Colors.raised : rises ? own.surface : own.background;
  return (
    <View
      style={[styles.arch, frame, { backgroundColor: ground }]}
      accessible={Boolean(label)}
      accessibilityRole={label ? 'image' : undefined}
      accessibilityLabel={label}
      testID={testID}>
      {uri && source && !rises ? (
        <Image
          source={source}
          style={
            face
              ? [styles.hung, hung(width, height, zoom)]
              : [styles.fill, { transform: [{ scale: zoom ?? BLEED }] }]
          }
          resizeMode="cover"
          accessibilityLabel=""
          testID={testID ? `${testID}-picture` : undefined}
        />
      ) : (
        // No picture, or none yet: the story's own light, as the mark draws it.
        <Svg width={width} height={height} viewBox="0 0 100 94">
          <Path d="M22,94 V50 A28,28 0 0 1 78,50 V94 Z" fill={own.accent} fillOpacity={0.2} />
          <Path d="M34,94 V54 A16,16 0 0 1 66,54 V94 Z" fill={own.accent} fillOpacity={0.85} />
        </Svg>
      )}
      {uri && source && rises ? (
        <Rising source={source} zoom={zoom ?? BLEED} testID={testID ? `${testID}-picture` : undefined} />
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  arch: { overflow: 'hidden' },
  fill: { width: '100%', height: '100%' },
  hung: { position: 'absolute' },
});
