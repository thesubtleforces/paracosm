/**
 * A story's map: one picture of its places, dark until the story reaches them.
 *
 * The game draws the picture once, from the story's plan, with every place on it and
 * nothing written. Here it lies under a night of its own, and each place the story has
 * come to is lit: a pool of light with its name by it, and a ring round the one the
 * story is in now. A place not reached yet is a faint mark with no name. A name is the
 * game's to give, and it gives one only for a place that has been found.
 *
 * Where no picture was drawn (or it cannot be fetched) there is nothing to light, and
 * whoever shows the map lists the places the story has been instead, as it always did.
 */

import { useId } from 'react';
import { Image, StyleSheet, Text, View } from 'react-native';
import Svg, { Circle, Defs, Mask, RadialGradient, Rect, Stop } from 'react-native-svg';

import { Colors, Fonts } from '@/constants/theme';
import type { StoryMap as MapTold } from '@/lib/api';
import { useColours } from '@/lib/look';
import { usePictureSource } from '@/lib/picture';

/** How far a place's light reaches, as a share of the map's width. */
export const LIGHT = 0.24;
/** How much of that reach is fully lit, before it begins to fall away. */
export const LIGHT_FULL = 0.5;
/** How round the map's shoulders are, as a share of its width: the one shape, a low arch. */
export const SHOULDER = 0.36;
/** The widest a map is drawn, however wide its card. */
export const MAX_SIDE = 420;
/** How wide a place's name may run, as a share of the map: never into the next column. */
export const NAME_WIDTH = 0.33;
/** How far a name stands from its mark, as a share of the map: clear of the ring round it. */
export const NAME_GAP = 0.042;
/** A place in the bottom row is named above its mark, where there is room. */
const LOW = 0.7;
/** The night a map lies under until its places are found. */
export const NIGHT = '#070A12';
export const DARK = 0.8;

type Props = {
  map: MapTold;
  /** The picture's address, made whole. */
  uri: string;
  /** The player's sign-in, for a map the game keeps for them alone. */
  token: string;
  /** How wide the map may be: its card's inside. */
  inside: number;
  /** Said when the picture cannot be shown, so that the list can be shown in its place. */
  onGone?: () => void;
};

/** What a screen reader is told in place of the picture. */
export function mapLabel(map: MapTold): string {
  const names = map.places.filter((place) => place.found && place.name).map((place) => place.name);
  return [`Map. ${map.words}`, names.length ? `Found: ${names.join(', ')}` : '', map.here].filter(Boolean).join('. ');
}

export function StoryMap({ map, uri, token, inside, onGone }: Props) {
  const colours = useColours();
  // Null while a browser is still fetching a map that is the player's own.
  const source = usePictureSource(uri, token);
  // Two maps on one page must not share the names their lights and their night go by.
  const id = `map${useId().replace(/[^A-Za-z0-9]/g, '')}`;
  const side = Math.min(Math.floor(inside), MAX_SIDE);
  const shoulder = Math.round(side * SHOULDER);
  const found = map.places.filter((place) => place.found);
  const nameWidth = Math.floor(side * NAME_WIDTH);
  const gap = Math.round(side * NAME_GAP);
  // A map is night whatever the story wears. A sunlit story's own accent is made to be
  // read on a pale page, and would be lost here: its map is marked in lamplight.
  const mark = colours.light ? Colors.accent : colours.accent;
  return (
    <View
      style={[styles.map, { width: side, height: side }]}
      accessible
      accessibilityRole="image"
      accessibilityLabel={mapLabel(map)}
      testID="story-map">
      <View
        style={[styles.frame, { borderTopLeftRadius: shoulder, borderTopRightRadius: shoulder }]}
        testID="story-map-frame">
        {source ? (
          <Image
            source={source}
            style={styles.fill}
            resizeMode="cover"
            accessibilityLabel=""
            onError={onGone}
            testID="story-map-picture"
          />
        ) : null}
        <Svg width={side} height={side} viewBox="0 0 100 100" style={styles.over} pointerEvents="none">
          <Defs>
            {/* One light, the same for every place: whole at its heart, gone at its edge. */}
            <RadialGradient id={`${id}l`} cx="50%" cy="50%" r="50%">
              <Stop offset="0" stopColor="#000" stopOpacity={1} />
              <Stop offset={LIGHT_FULL} stopColor="#000" stopOpacity={1} />
              <Stop offset="1" stopColor="#000" stopOpacity={0} />
            </RadialGradient>
            {/* The night is everywhere a light is not. Two lights that meet are one pool. */}
            <Mask id={`${id}n`} x="0" y="0" width="100" height="100" maskUnits="userSpaceOnUse" testID="map-lights">
              <Rect x="0" y="0" width="100" height="100" fill="#fff" />
              {found.map((place, index) => (
                <Circle
                  key={index}
                  cx={place.x * 100}
                  cy={place.y * 100}
                  r={LIGHT * 100}
                  fill={`url(#${id}l)`}
                  testID="map-light"
                />
              ))}
            </Mask>
          </Defs>
          <Rect
            x="0"
            y="0"
            width="100"
            height="100"
            fill={NIGHT}
            fillOpacity={DARK}
            mask={`url(#${id}n)`}
            testID="map-night"
          />
          {map.places.map((place, index) =>
            place.found ? (
              <Circle
                key={index}
                cx={place.x * 100}
                cy={place.y * 100}
                r={1.9}
                fill={mark}
                stroke={NIGHT}
                strokeOpacity={0.8}
                strokeWidth={0.9}
                testID="map-found"
              />
            ) : (
              // Somewhere the story has not been: that it is there is all that is said.
              <Circle
                key={index}
                cx={place.x * 100}
                cy={place.y * 100}
                r={1.7}
                fill="none"
                stroke="#D5DCE8"
                strokeOpacity={0.6}
                strokeWidth={0.45}
                strokeDasharray="1 0.9"
                testID="map-unfound"
              />
            ),
          )}
          {map.places
            .filter((place) => place.found && place.here)
            .map((place, index) => (
              <Circle
                key={index}
                cx={place.x * 100}
                cy={place.y * 100}
                r={3.7}
                fill="none"
                stroke={mark}
                strokeWidth={0.75}
                testID="map-here"
              />
            ))}
        </Svg>
      </View>
      {found.map((place, index) =>
        place.name ? (
          <View
            key={index}
            pointerEvents="none"
            testID="map-named"
            style={[
              styles.named,
              { width: nameWidth, left: place.x * side - nameWidth / 2 },
              place.y > LOW ? { bottom: side - place.y * side + gap } : { top: place.y * side + gap },
            ]}>
            <View style={styles.pill}>
              <Text style={[styles.name, place.here ? { color: mark } : null]} numberOfLines={3} testID="map-name">
                {place.name}
              </Text>
            </View>
          </View>
        ) : null,
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  map: { alignSelf: 'center' },
  frame: {
    position: 'absolute',
    left: 0,
    top: 0,
    right: 0,
    bottom: 0,
    overflow: 'hidden',
    borderBottomLeftRadius: 10,
    borderBottomRightRadius: 10,
    backgroundColor: NIGHT,
  },
  fill: { width: '100%', height: '100%' },
  over: { position: 'absolute', left: 0, top: 0 },
  named: { position: 'absolute', alignItems: 'center' },
  pill: { backgroundColor: 'rgba(7, 10, 18, 0.8)', borderRadius: 9, paddingHorizontal: 6, paddingVertical: 2 },
  name: { color: '#FFFFFF', fontFamily: Fonts.sansBold, fontSize: 11.5, lineHeight: 14.5, textAlign: 'center' },
});
