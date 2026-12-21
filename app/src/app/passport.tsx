/**
 * The passport: every ending found, each in the arch of its story, the ones not found yet
 * as empty arches, and what was kept: one thing from each story finished, with an empty
 * place for each story on the shelf that nothing has been kept from yet. Drawn from what
 * the game sends; a game too old to send it is asked for the same things as a card of words.
 */

import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { Pressable, StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import { Arch } from '@/components/arch';
import { CardView } from '@/components/card-screen';
import { Mark } from '@/components/mark';
import { Body, Busy, Muted, Said, Screen, Title } from '@/components/ui';
import { Colors, Fonts, MaxContentWidth, Spacing } from '@/constants/theme';
import { ApiError, type PassportView } from '@/lib/api';
import { useSession } from '@/lib/session';

const ACROSS = 3;
const GAP = Spacing.two + 4;
/** A keepsake's arch is smaller than an ending's: four to a row, so the two are not taken for each other. */
const KEPT_ACROSS = 4;

export default function PassportScreen() {
  const { api } = useSession();
  const { width } = useWindowDimensions();
  const [book, setBook] = useState<PassportView | null>(null);
  const [older, setOlder] = useState(false);
  const [problem, setProblem] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let live = true;
    api
      .passport()
      .then((found) => live && setBook(found))
      .catch((error: unknown) => {
        if (!live) return;
        // A game from before the passport was drawn: its card says the same.
        if (error instanceof ApiError && error.status === 404) setOlder(true);
        else setProblem(error instanceof Error ? error.message : 'Something went wrong.');
      });
    return () => {
      live = false;
    };
  }, [api]);

  if (older) {
    return (
      <Screen>
        <Title>Passport</Title>
        <CardView command="passport" />
      </Screen>
    );
  }
  if (!book) {
    return (
      <Screen>
        <Title>Passport</Title>
        {problem ? <Body style={styles.problem}>{problem}</Body> : <Busy label="Opening your passport" />}
      </Screen>
    );
  }

  const column = Math.min(width, MaxContentWidth) - Spacing.three * 2;
  const arch = Math.floor((column - GAP * (ACROSS - 1)) / ACROSS);
  const small = Math.floor((column - GAP * (KEPT_ACROSS - 1)) / KEPT_ACROSS);
  const again = async (data: string) => {
    setBusy(true);
    setProblem('');
    try {
      await api.move({ kind: 'tap', data });
      router.navigate('/story'); // the story begins again: that is the story screen's
    } catch (error) {
      setProblem(error instanceof Error ? error.message : 'Something went wrong.');
    } finally {
      setBusy(false);
    }
  };
  // A place for each story on the shelf that nothing has been kept from yet. (An empty
  // passport is one line from the Game Master, and no rows of empty places under it.)
  const places = book.to_keep ?? [];
  // An empty arch for each ending still to find, a row's worth at most for one story.
  const unfound = book.unfound.flatMap((story) =>
    Array.from({ length: Math.min(story.left, ACROSS) }, (_, index) => ({ ...story, key: `${story.world}-${index}` })),
  );

  return (
    <Screen>
      <View style={styles.head}>
        <View style={styles.headWords}>
          <Title>Passport</Title>
          <Muted style={styles.line}>{book.words.line}</Muted>
        </View>
        {book.words.founder ? (
          <View style={styles.founder} testID="founder">
            <Mark size={22} tile={null} />
            <Text style={styles.founderWords}>{book.words.founder}</Text>
          </View>
        ) : null}
      </View>

      {book.endings.length === 0 ? (
        <Said testID="passport-empty">{book.words.empty}</Said>
      ) : (
        <>
          <Text style={styles.kicker} accessibilityRole="header" testID="passport-count">
            {book.words.count}
          </Text>
          <View style={styles.grid}>
            {book.endings.map((ending) => (
              <View key={`${ending.world}-${ending.title}`} style={{ width: arch }} testID="ending-found">
                <Arch width={arch} uri={ending.art ? api.absolute(ending.art) : ''} look={ending.look} />
                <Text style={styles.ending}>{ending.title || ending.story}</Text>
                {ending.title ? <Muted style={styles.story}>{ending.story}</Muted> : null}
              </View>
            ))}
            {unfound.map((story) => (
              <Pressable
                key={story.key}
                accessibilityRole="button"
                accessibilityLabel={`${book.words.not_yet}: ${story.story}`}
                disabled={busy}
                onPress={() => void again(story.data)}
                style={({ pressed }) => [{ width: arch }, pressed && styles.pressed]}
                testID="ending-unfound">
                <Arch width={arch} empty />
                <Muted style={styles.notYet}>{book.words.not_yet}</Muted>
                <Muted style={styles.story}>{story.story}</Muted>
              </Pressable>
            ))}
          </View>
        </>
      )}

      {book.keepsakes.length || (places.length && book.endings.length) ? (
        <View style={styles.kept}>
          <Text style={styles.kicker} accessibilityRole="header">
            {book.words.kept}
          </Text>
          {/* What a keepsake is: said here, because nothing else on the page does. */}
          <Muted style={styles.line}>{book.words.kept_how || book.words.carried}</Muted>
          <View style={styles.grid}>
            {book.keepsakes.map((kept, index) => (
              // Each in an arch of its story's own light: something carried out of it.
              <View
                key={`${kept.story}-${index}`}
                style={{ width: small }}
                accessible
                accessibilityLabel={`${kept.item}. ${book.words.kept_from.replace('{title}', kept.story)}`}
                testID="keepsake">
                <Arch width={small} look={kept.look ?? null} />
                <Text style={styles.item}>{kept.item}</Text>
                <Muted style={styles.story}>{kept.story}</Muted>
              </View>
            ))}
            {places.map((place) => (
              <View
                key={`place-${place.story}`}
                style={{ width: small }}
                accessible
                accessibilityLabel={`${book.words.kept_none ?? ''}: ${place.story}`}
                testID="keepsake-place">
                <Arch width={small} empty />
                <Muted style={styles.notYet}>{book.words.kept_none ?? ''}</Muted>
                <Muted style={styles.story}>{place.story}</Muted>
              </View>
            ))}
          </View>
        </View>
      ) : null}
      {problem ? <Body style={styles.problem}>{problem}</Body> : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  head: { flexDirection: 'row', alignItems: 'flex-start', gap: Spacing.three },
  headWords: { flex: 1, gap: Spacing.one },
  line: { fontSize: 15, lineHeight: 21 },
  founder: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.two,
    paddingVertical: Spacing.two,
    paddingHorizontal: Spacing.three - 2,
    borderRadius: 999,
    borderWidth: 1,
    borderColor: Colors.line,
  },
  founderWords: { color: Colors.text, fontFamily: Fonts.sansBold, fontSize: 14 },
  kicker: {
    color: Colors.muted,
    fontFamily: Fonts.sansBold,
    fontSize: 12.5,
    letterSpacing: 1.1,
    textTransform: 'uppercase',
  },
  grid: { flexDirection: 'row', flexWrap: 'wrap', columnGap: GAP, rowGap: Spacing.three + 4 },
  ending: { color: Colors.text, fontFamily: Fonts.sansBold, fontSize: 14.5, lineHeight: 19, marginTop: Spacing.two },
  story: { fontSize: 12.5, lineHeight: 17, marginTop: 2 },
  notYet: { fontSize: 14, lineHeight: 19, marginTop: Spacing.two },
  pressed: { opacity: 0.6 },
  kept: { gap: Spacing.two + 2 },
  item: { color: Colors.text, fontFamily: Fonts.sansBold, fontSize: 13, lineHeight: 17, marginTop: Spacing.two },
  problem: { color: Colors.danger },
});
