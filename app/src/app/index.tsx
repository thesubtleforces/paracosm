import { router } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Image, Pressable, StyleSheet, TextInput, View } from 'react-native';

import { BLEED } from '@/components/arch';
import { useAsk } from '@/components/card-screen';
import { HeroChoice } from '@/components/hero-choice';
import { ReplyView } from '@/components/reply-view';
import { Icon } from '@/components/icon';
import { Body, Busy, Button, Card, Epigraph, Heading, Muted, Name, Said, Screen, Told } from '@/components/ui';
import { Colors, Fonts, Spacing } from '@/constants/theme';
import type { Choice, Home, World } from '@/lib/api';
import { useWear } from '@/lib/look';
import { useSession } from '@/lib/session';

/** How long a face being drawn is waited for before the shelf is looked at again, each
 *  time: a face takes a few seconds when the game is quiet and a minute when it is busy
 *  writing stories, and one that is not coming is not asked after for ever. */
const FACE_LOOKS_MS = [2500, 2500, 5000, 10000, 20000, 40000];

export default function HomeScreen() {
  const { api, inTelegram, takeCode } = useSession();
  const [home, setHome] = useState<Home | null>(null);
  const [failed, setFailed] = useState('');
  const [idea, setIdea] = useState('');
  // A story from the shelf whose hero is being chosen. From there on the app is inside
  // that story and wears its colours; on the shelf it is by itself.
  const [choosing, setChoosing] = useState<World | null>(null);
  useWear(choosing ? (choosing.look ?? null) : null);
  // Beginning a story is a question put to the game. If a story begins, the story screen
  // takes over. Anything else the game says (the doors are closed, a place in the line, a
  // choice of length, an allowance used up) is its answer, and is shown here.
  const { reply, busy, problem, ask: begin, clear } = useAsk();

  // Readings of the shelf are numbered. One that comes back after a later one was asked
  // for is old news: it is not put on screen over the newer, and answers nothing.
  const readings = useRef(0);
  const load = useCallback(async () => {
    const mine = (readings.current += 1);
    const found = await api.home();
    if (mine !== readings.current) return null;
    setHome(found);
    return found;
  }, [api]);
  // What a reading says of the story whose hero is being chosen, shown where they are
  // still choosing. If they have gone back to the shelf, nothing is opened.
  const choose = useCallback((fresh: Home | null) => {
    if (fresh) setChoosing((now) => fresh.worlds.find((world) => world.id === now?.id) ?? now);
  }, []);

  // A hero of their own whose face is still being drawn: the shelf is looked at again in
  // a moment, a few times, so that the face arrives where they are looking.
  const coming = (choosing?.heroes ?? []).some((hero) => hero.coming);
  const [looked, setLooked] = useState(0);
  useEffect(() => {
    if (!coming) {
      if (looked) setLooked(0); // the next face to be drawn has all its looks
      return undefined;
    }
    if (looked >= FACE_LOOKS_MS.length) return undefined;
    const timer = setTimeout(async () => {
      try {
        choose(await load());
      } catch {
        // No connection just now: looked at again in a moment.
      } finally {
        setLooked((soFar) => soFar + 1);
      }
    }, FACE_LOOKS_MS[looked]);
    return () => clearTimeout(timer);
  }, [coming, looked, load, choose]);

  useEffect(() => {
    let live = true;
    (async () => {
      try {
        await load();
        if (!live) return;
        const code = inTelegram ? '' : takeCode();
        // Opened from a card someone passed on: go straight to what it opens. An invitation
        // opens nothing: its work was done when it let this install in, and what follows
        // it is the shelf.
        if (code && !code.startsWith('inv-')) void begin({ kind: 'start', payload: code });
      } catch (error) {
        if (live) setFailed(error instanceof Error ? error.message : 'Something went wrong.');
      }
    })();
    return () => {
      live = false;
    };
  }, [load, begin, inTelegram, takeCode]);

  if (!home) return <Screen>{failed ? <Body>{failed}</Body> : <Busy label="Looking at the shelf" />}</Screen>;
  if (reply) {
    return (
      <Screen>
        <Name />
        <ReplyView
          reply={reply}
          absolute={(url) => api.absolute(url)}
          busy={busy}
          onChoose={(choice: Choice) => void begin({ kind: 'tap', data: choice.data })}
        />
        {problem ? <Body style={styles.problem}>{problem}</Body> : null}
        {busy ? <Busy label="Opening it" /> : null}
        <Button
          testID="back-to-shelf"
          label="Back to the shelf"
          onPress={() => {
            clear();
            setChoosing(null);
            void load().catch(() => undefined);
          }}
        />
      </Screen>
    );
  }
  if (choosing) {
    return (
      <HeroChoice
        world={choosing}
        words={home.words}
        // Beginning is a new player's word that they are an adult: said where they tap.
        adults={home.player.new ? home.words.adults : undefined}
        absolute={(url) => api.absolute(url)}
        busy={busy}
        problem={problem}
        onBegin={(hero) => void begin({ kind: 'tap', data: hero.data })}
        onBack={() => setChoosing(null)}
        // Someone of their own, from a sentence. Once made, the shelf is read again, and
        // this story's people come back with theirs among them.
        onDescribe={async (sentence, agree) => {
          const made = await api.describeHero(sentence, agree);
          if (!made.hero) {
            return { words: made.words || 'Not that one. Tell me about someone else.', ask: made.ask };
          }
          choose(await load());
          setLooked(0); // someone new: their face has all its looks
          return { words: '' };
        }}
        // What the game asked back about the sentence, answered by one of its buttons.
        onAnswer={async (answer) => (await api.answerHero(answer)).words}
        token={api.token}
      />
    );
  }
  return (
    <Screen>
      <Name word={home.words.word} />
      {/* The Game Master speaks first, and nothing stands above it: two lines of a story
          did, with nothing to say whose they were. Each story's own are on its card. */}
      <Said testID="welcome">{home.words.welcome}</Said>
      {problem ? <Body style={styles.problem}>{problem}</Body> : null}
      {home.open ? (
        <Card>
          <Muted style={styles.kicker}>Your story</Muted>
          <Body style={styles.strong}>{home.open.title}</Body>
          <View style={styles.own}>
            <Icon name="goal" size={18} colour={Colors.accent} />
            <Body style={[styles.goal, styles.ownWords]}>{home.open.goal}</Body>
          </View>
          {home.open.status ? <Muted>{home.open.status}</Muted> : null}
          <Button kind="accent" testID="continue" label="Go on with it" onPress={() => router.navigate('/story')} />
        </Card>
      ) : null}
      {inTelegram ? (
        <Card>
          <Body>In Telegram, the story is played in your chat with the game.</Body>
          <Muted>This is where you look at it: the Table tab has the map, the sheet and the quest log.</Muted>
        </Card>
      ) : (
        <>
          {home.daily ? (
            <Card>
              <Muted style={styles.kicker}>
                The Daily · {home.daily.serial}, chapter {home.daily.chapter}
              </Muted>
              <Body style={styles.strong}>{home.daily.title}</Body>
              <Muted>One go each. Then see how everyone chose.</Muted>
              <Button
                label={home.daily.finished ? 'See how everyone chose' : home.daily.begun ? 'Go on with today’s chapter' : 'Play today’s chapter'}
                disabled={busy}
                onPress={() => void begin({ kind: 'command', name: 'daily' })}
              />
            </Card>
          ) : null}
          {/* The stories are a part of the screen with a name of its own, and the line
              under it is the Game Master's still: in its face, not a label's. */}
          <Heading testID="shelf-heading">On the shelf</Heading>
          <Told testID="shelf">{home.words.shelf ?? 'Choose a story'}</Told>
          {home.worlds.map((world) => (
            <Pressable
              key={world.id}
              accessibilityRole="button"
              accessibilityLabel={`Begin ${world.title}`}
              testID={`world-${world.id}`}
              disabled={busy}
              // A story with several to play asks who first. One with a single hero, and
              // any story of an older game, begins at this tap.
              onPress={() =>
                (world.heroes?.length ?? 0) > 1 ? setChoosing(world) : void begin({ kind: 'tap', data: world.data })
              }>
              <Card style={styles.world}>
                {world.art ? (
                  // Drawn with the bleed every picture has, so that its own edge is
                  // outside the frame and never a gap in it.
                  <View style={styles.art} testID="world-art">
                    <Image
                      source={{ uri: api.absolute(world.art) }}
                      style={styles.artPicture}
                      resizeMode="cover"
                      accessibilityLabel=""
                      testID="world-art-picture"
                    />
                  </View>
                ) : null}
                <View style={styles.worldText}>
                  {world.genre ? <Muted style={styles.kicker}>{world.genre}</Muted> : null}
                  <Body style={styles.worldTitle}>{world.title}</Body>
                  {/* The story's own two lines, under its name, where it is plain whose
                      they are. Then who you are in it and what you must do. */}
                  <Epigraph small testID={`hook-${world.id}`}>
                    {world.hook}
                  </Epigraph>
                  <Muted>{world.pitch}</Muted>
                </View>
              </Card>
            </Pressable>
          ))}
          <Card>
            <View style={styles.own}>
              <Icon name="pen" size={20} colour={Colors.accent} />
              <Body style={styles.ownWords}>Or tell me about a world of your own</Body>
            </View>
            <Muted>
              A sentence or two will do: your own idea, or something in the spirit of a story
              you love. I'll build it.
            </Muted>
            <TextInput
              accessibilityLabel="Describe the world you want"
              testID="idea"
              placeholder="A heist on a floating casino…"
              placeholderTextColor={Colors.muted}
              style={styles.input}
              value={idea}
              onChangeText={setIdea}
              multiline
            />
            <Button
              kind="accent"
              testID="build"
              label="Build it"
              disabled={busy || idea.trim().split(/\s+/).length < 3}
              onPress={() => void begin({ kind: 'command', name: 'build', text: idea.trim() })}
            />
          </Card>
          <Muted>{home.words.adults}</Muted>
        </>
      )}
      {busy ? <Busy label="Opening it" /> : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  problem: { color: Colors.danger },
  strong: { fontFamily: Fonts.sansBold },
  kicker: { fontFamily: Fonts.sansBold, textTransform: 'uppercase', letterSpacing: 0.9, fontSize: 11.5, lineHeight: 16 },
  goal: { color: Colors.accent },
  // A story on the shelf: its picture in an arch, as every picture in the app is.
  world: { padding: Spacing.two + 2, paddingBottom: 0, overflow: 'hidden' },
  worldText: { paddingVertical: Spacing.three - 2, paddingHorizontal: Spacing.two - 2, gap: Spacing.one },
  worldTitle: { fontFamily: Fonts.bookMedium, fontSize: 21, lineHeight: 26 },
  art: {
    width: '100%',
    aspectRatio: 16 / 9,
    backgroundColor: Colors.raised,
    borderTopLeftRadius: 96,
    borderTopRightRadius: 96,
    overflow: 'hidden',
  },
  artPicture: { width: '100%', height: '100%', transform: [{ scale: BLEED }] },
  own: { flexDirection: 'row', alignItems: 'center', gap: Spacing.two + 2 },
  ownWords: { flex: 1, fontFamily: Fonts.sansBold },
  input: {
    minHeight: 72,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: Colors.line,
    backgroundColor: Colors.background,
    color: Colors.text,
    padding: Spacing.three,
    fontSize: 16,
    textAlignVertical: 'top',
  },
});
