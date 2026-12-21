/**
 * Who will you be? The first thing done inside a story from the shelf: its ready heroes,
 * each with their face in the one shape, and one lamplight button to begin as the one
 * chosen. The first of them is chosen already, so a story is still two taps away.
 *
 * It is drawn in the story's own colours: the screen that shows it says which to wear.
 */

import { useState } from 'react';
import { Pressable, Text, useWindowDimensions, View } from 'react-native';

import { Arch } from '@/components/arch';
import { Icon } from '@/components/icon';
import { Busy, Button, Muted, Screen } from '@/components/ui';
import { Fonts, MaxContentWidth, Spacing } from '@/constants/theme';
import type { Home, Playable, World } from '@/lib/api';
import { makeStyles, useColours } from '@/lib/look';

/** How tall a face's arch stands for its width, as on the board. */
const FACE_RISE = 0.8;
const GAP = Spacing.three - 4;

/** The game's own words with their blank filled, or plain ones for an older game. */
function said(words: string | undefined, blank: string, value: string, plain: string): string {
  return words ? words.replace(`{${blank}}`, value) : plain;
}

const COUNTED = ['', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine'];

type Props = {
  world: World;
  words: Home['words'];
  /** Said under the button to someone who has not played before: beginning is their word
   *  that they are an adult. */
  adults?: string;
  absolute: (url: string) => string;
  busy?: boolean;
  /** Something that went wrong in asking the game to begin. */
  problem?: string;
  onBegin: (hero: Playable) => void;
  onBack: () => void;
};

export function HeroChoice({ world, words, adults, absolute, busy, problem, onBegin, onBack }: Props) {
  const styles = useStyles();
  const colours = useColours();
  const { width } = useWindowDimensions();
  const [chosen, setChosen] = useState(0);
  const heroes = world.heroes ?? [];
  const hero = heroes[Math.min(chosen, heroes.length - 1)];
  // Four or fewer stand two abreast, as they were drawn. More stand three abreast, so
  // that all of them are seen at once.
  const across = heroes.length > 4 ? 3 : 2;
  const column = Math.min(width, MaxContentWidth) - Spacing.three * 2;
  const cell = Math.floor((column - GAP * (across - 1)) / across);
  const count = COUNTED[heroes.length] ?? String(heroes.length);
  const first = hero.name.split(' ')[0];
  return (
    <Screen
      footer={
        <View style={styles.foot}>
          {hero.means ? (
            // What the one chosen does best, and what that is in plain words. A face's
            // tile has room for the strength's name and no more; "Presence" by itself
            // says little to anyone who has not sat at a tabletop.
            <Text style={styles.means} testID="best-means">
              {hero.means}
            </Text>
          ) : null}
          <Button
            kind="accent"
            testID="begin-as"
            label={said(words.hero?.begin, 'name', first, `Begin as ${first}`)}
            disabled={busy}
            onPress={() => onBegin(hero)}
          />
          {busy ? <Busy label="Opening it" /> : null}
          {adults ? <Muted style={styles.adults}>{adults}</Muted> : null}
        </View>
      }>
      <View style={styles.top}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Back to the shelf"
          testID="hero-back"
          hitSlop={10}
          onPress={onBack}
          style={({ pressed }) => [styles.back, pressed && styles.pressed]}>
          <Icon name="back" size={22} colour={colours.text} />
        </Pressable>
        <Text style={styles.story} numberOfLines={1}>
          {world.title}
        </Text>
      </View>
      <View style={styles.head}>
        <Text style={styles.ask} accessibilityRole="header">
          {words.hero?.ask ?? 'Who will you be?'}
        </Text>
        <Muted>{said(words.hero?.line, 'count', count, 'The story is the same; what comes easily is not.')}</Muted>
      </View>
      {problem ? <Text style={styles.problem}>{problem}</Text> : null}
      <View style={styles.grid} accessibilityRole="radiogroup">
        {heroes.map((each, index) => {
          const on = index === chosen;
          return (
            <Pressable
              key={each.name}
              accessibilityRole="radio"
              accessibilityState={{ selected: on, checked: on }}
              // Said twice over: a browser reads the second and not the first.
              aria-checked={on}
              accessibilityLabel={`${each.name}, ${each.concept}. ${each.look}`}
              testID={`hero-${index}`}
              onPress={() => setChosen(index)}
              style={({ pressed }) => [{ width: cell }, styles.hero, pressed && styles.pressed]}>
              <View
                style={[
                  styles.ring,
                  { borderTopLeftRadius: cell / 2, borderTopRightRadius: cell / 2 },
                  on && styles.ringOn,
                ]}>
                <Arch
                  width={cell - 8}
                  rise={FACE_RISE}
                  face
                  uri={each.face ? absolute(each.face) : ''}
                  look={world.look}
                  testID={`hero-face-${index}`}
                />
              </View>
              <Text style={styles.name}>{each.name}</Text>
              <Text style={styles.concept}>{each.concept}</Text>
              <Text style={styles.best}>{said(words.hero?.best, 'stat', each.best, `Best at ${each.best}`)}</Text>
            </Pressable>
          );
        })}
      </View>
    </Screen>
  );
}

const useStyles = makeStyles((colours) => ({
  top: { flexDirection: 'row', alignItems: 'center', gap: Spacing.two },
  back: { width: 36, height: 36, alignItems: 'center', justifyContent: 'center', marginLeft: -8 },
  story: { flex: 1, color: colours.text, fontFamily: Fonts.bookMedium, fontSize: 21, lineHeight: 27 },
  head: { gap: Spacing.one },
  ask: { color: colours.text, fontFamily: Fonts.bookMedium, fontSize: 28, lineHeight: 33 },
  grid: { flexDirection: 'row', flexWrap: 'wrap', columnGap: GAP, rowGap: Spacing.three },
  hero: { gap: 3 },
  pressed: { opacity: 0.6 },
  // The chosen one stands in a ring of the story's own light.
  ring: { padding: 2, borderWidth: 2, borderColor: 'transparent', marginBottom: 3 },
  ringOn: { borderColor: colours.accent },
  name: { color: colours.text, fontFamily: Fonts.sansBold, fontSize: 15.5, lineHeight: 20 },
  concept: { color: colours.muted, fontFamily: Fonts.sans, fontSize: 12.5, lineHeight: 17 },
  best: { color: colours.accent, fontFamily: Fonts.sansBold, fontSize: 12, lineHeight: 16 },
  problem: { color: colours.danger, fontFamily: Fonts.sans, fontSize: 15, lineHeight: 21 },
  foot: { gap: Spacing.one + 2 },
  adults: { fontSize: 12, lineHeight: 16, textAlign: 'center' },
  means: { color: colours.text, fontFamily: Fonts.sans, fontSize: 14, lineHeight: 19, textAlign: 'center' },
}));
