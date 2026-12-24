/**
 * Who will you be? The first thing done inside a story from the shelf: its ready heroes,
 * each with their face in the one shape, and one lamplight button to begin as the one
 * chosen. The first of them is chosen already, so a story is still two taps away.
 *
 * It is drawn in the story's own colours: the screen that shows it says which to wear.
 */

import { useEffect, useState } from 'react';
import { Pressable, Text, TextInput, useWindowDimensions, View } from 'react-native';

import { Arch } from '@/components/arch';
import { Icon } from '@/components/icon';
import { heroZoom } from '@/components/people';
import { Busy, Button, Muted, Screen } from '@/components/ui';
import { Fonts, MaxContentWidth, Spacing } from '@/constants/theme';
import type { HeroAsk, Home, Playable, World } from '@/lib/api';
import { makeStyles, useColours } from '@/lib/look';

/** How tall a face's arch stands for its width, as on the board. */
const FACE_RISE = 0.8;
const GAP = Spacing.three - 4;

/** The game's own words with their blank filled, or plain ones for an older game. */
function filled(words: string | undefined, blank: string, value: string, plain: string): string {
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
  /** Make a hero of the player's own from a sentence. Answers with nothing when they
   *  were made (the story's people then come again with theirs among them), or with the
   *  Game Master's word on why not. Left out, nobody is offered one. */
  onDescribe?: (sentence: string, agree: boolean) => Promise<HeroTold>;
  /** Answer what the game asked back about a sentence. Answers with its word on that. */
  onAnswer?: (answer: string) => Promise<string>;
  /** The player's sign-in: the face of a hero of their own is theirs alone, and is
   *  asked for as them. */
  token?: string;
};

/** What came of a sentence: nothing said when they were made; or the Game Master's word
 *  on why not, and what it asks back, if anything. */
export type HeroTold = { words: string; ask?: HeroAsk[] };

/** A sentence shorter than this says too little to make anyone of. */
const LEAST = 8;

export function HeroChoice({
  world, words, adults, absolute, busy, problem, onBegin, onBack, onDescribe, onAnswer, token,
}: Props) {
  const styles = useStyles();
  const colours = useColours();
  const { width } = useWindowDimensions();
  const [chosen, setChosen] = useState(0);
  // The box where someone of their own is written: shut until asked for.
  const [writing, setWriting] = useState(false);
  const [sentence, setSentence] = useState('');
  const [making, setMaking] = useState(false);
  const [said, setSaid] = useState('');
  // What the game asked back about the sentence, for as long as it is unanswered.
  const [ask, setAsk] = useState<HeroAsk[]>([]);
  // Once made, they are the one chosen as soon as the story's people come again.
  const [made, setMade] = useState(false);
  const heroes = world.heroes ?? [];
  const mine = heroes.findIndex((each) => each.own);
  useEffect(() => {
    if (made && mine >= 0) {
      setChosen(mine);
      setMade(false);
      setWriting(false);
      setSentence('');
    }
  }, [made, mine]);
  const describe = async () => {
    if (!onDescribe) return;
    setMaking(true);
    setSaid('');
    setAsk([]);
    try {
      // Whether the button they pressed was the one that says they may play: the game
      // words it so for whoever has yet to say it, and is told that it was pressed.
      const told = await onDescribe(sentence.trim(), words.hero?.agree === true);
      if (told.words) {
        setSaid(told.words);
        setAsk(told.ask ?? []);
      } else setMade(true);
    } catch (error) {
      setSaid(error instanceof Error ? error.message : 'Something went wrong.');
    } finally {
      setMaking(false);
    }
  };
  const answer = async (which: string) => {
    if (!onAnswer) return;
    setMaking(true);
    try {
      // The question is answered once: its buttons go, and the game's word stands.
      setSaid(await onAnswer(which));
      setAsk([]);
    } catch (error) {
      setSaid(error instanceof Error ? error.message : 'Something went wrong.');
    } finally {
      setMaking(false);
    }
  };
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
            label={filled(words.hero?.begin, 'name', first, `Begin as ${first}`)}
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
        <Muted>{filled(words.hero?.line, 'count', count, 'The story is the same; what comes easily is not.')}</Muted>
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
                  token={token}
                  zoom={heroZoom(each.face)}
                  look={world.look}
                  testID={`hero-face-${index}`}
                />
              </View>
              <Text style={styles.name}>{each.name}</Text>
              <Text style={styles.concept}>{each.concept}</Text>
              <Text style={styles.best}>
                {each.own ? `${words.hero?.yours ?? 'Yours'} · ` : ''}
                {filled(words.hero?.best, 'stat', each.best, `Best at ${each.best}`)}
              </Text>
            </Pressable>
          );
        })}
      </View>
      {onDescribe && words.hero?.write ? (
        // Someone of the player's own, from a sentence. A game too old to make one has no
        // words for it, and nothing is offered.
        <View style={styles.own}>
          {writing ? (
            <>
              <Text style={styles.ownAsk}>{words.hero.write_ask}</Text>
              <TextInput
                testID="describe-input"
                accessibilityLabel={words.hero.write_ask}
                style={styles.ownInput}
                value={sentence}
                onChangeText={setSentence}
                placeholder={words.hero.placeholder}
                placeholderTextColor={colours.muted}
                editable={!making}
                multiline
                maxLength={300}
              />
              {said ? (
                <Text style={styles.ownSaid} testID="describe-said">
                  {said}
                </Text>
              ) : null}
              {/* What the game asks back, in its own words: a button for each answer. */}
              {onAnswer
                ? ask.map((each) => (
                    <Button
                      key={each.answer}
                      testID={`describe-answer-${each.answer}`}
                      label={each.label}
                      disabled={making}
                      onPress={() => void answer(each.answer)}
                    />
                  ))
                : null}
              <Button
                testID="describe-make"
                label={words.hero.make ?? 'Make them'}
                disabled={making || sentence.trim().length < LEAST}
                onPress={() => void describe()}
              />
              {making ? <Busy label="Making them" /> : null}
            </>
          ) : (
            <Pressable
              accessibilityRole="button"
              testID="describe-own"
              hitSlop={8}
              onPress={() => setWriting(true)}
              style={({ pressed }) => pressed && styles.pressed}>
              <Text style={styles.ownLink}>
                {mine >= 0 ? (words.hero.write_again ?? words.hero.write) : words.hero.write}
              </Text>
            </Pressable>
          )}
        </View>
      ) : null}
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
  // Someone of the player's own: a line under the faces, and the box it opens.
  own: { gap: Spacing.two, marginTop: Spacing.one },
  ownLink: {
    color: colours.accent, fontFamily: Fonts.sansBold, fontSize: 15, lineHeight: 21,
    textDecorationLine: 'underline',
  },
  ownAsk: { color: colours.text, fontFamily: Fonts.book, fontSize: 17, lineHeight: 24 },
  ownInput: {
    color: colours.text, fontFamily: Fonts.sans, fontSize: 16, lineHeight: 22, minHeight: 66,
    borderWidth: 1, borderColor: colours.muted, borderRadius: 10, padding: Spacing.two,
    textAlignVertical: 'top',
  },
  ownSaid: { color: colours.text, fontFamily: Fonts.book, fontSize: 16, lineHeight: 22 },
}));
