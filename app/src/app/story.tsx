import { router } from 'expo-router';
import { type ComponentRef, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Icon } from '@/components/icon';
import { AskToNotify } from '@/components/notify-card';
import { ReplyView, unmarked } from '@/components/reply-view';
import { Body, Busy, Button, Muted } from '@/components/ui';
import { Fonts, MaxContentWidth, Spacing } from '@/constants/theme';
import { ApiError, type Choice, type Look, type Move, type Reply, type Turn } from '@/lib/api';
import { diceLanded } from '@/lib/feel';
import { follower } from '@/lib/later';
import { makeStyles, useColours, useWear } from '@/lib/look';
import { useSession } from '@/lib/session';

const RECENT = 30; // how many turns back the screen opens with

/** The goal and where things stand, from what the game last said about them. */
export function standing(turns: Turn[], fallback: { goal: string; status: string }) {
  let goal = fallback.goal;
  let status = fallback.status;
  for (const turn of turns) {
    const reply = turn.reply;
    if (!reply) continue;
    if (reply.pin) goal = unmarked(reply.pin.split('\n')[0]);
    if (reply.status && (reply.kind === 'scene' || reply.kind === 'ending')) status = reply.status;
    if (reply.kind === 'ending') status = '';
  }
  return { goal, status };
}

/** From which turn on the choices can still be taken: the last one that is not an aside. */
export function liveFrom(turns: Turn[]): number {
  for (let index = turns.length - 1; index >= 0; index -= 1) {
    const reply = turns[index].reply;
    if (reply && !reply.aside && reply.kind !== 'media' && reply.kind !== 'none') return index;
  }
  return 0;
}

/**
 * What the box to type in is to say: the hint of the turn the player is answering. A
 * picture that arrives after a scene is the newest thing on the page and says nothing, so
 * the box used to lose the scene's own words ("...or tell me what you'd rather do.") as
 * soon as the picture came.
 */
export function prompting(turns: Turn[]): string {
  const answering = turns[liveFrom(turns)]?.reply;
  return answering?.placeholder || answering?.say || '';
}

/** The scene a story opens on is the one that says its goal: no other scene does. */
export function isOpening(reply: Reply | undefined): boolean {
  return reply?.kind === 'scene' && Boolean(reply.goal);
}

/**
 * Where the story at this table opens, among the turns the screen holds, and the picture
 * the game sent after that opening. In a chat the picture follows the scene as a message
 * of its own. Here the opening stands under it, so it is drawn once, over the scene, and
 * not a second time beneath it. A picture that comes after the story has moved on is the
 * next scene's, not the opening's.
 */
export function openingOf(turns: Turn[]): { scene: number; picture: number; url: string } | null {
  let scene = -1;
  for (let index = turns.length - 1; index >= 0 && scene < 0; index -= 1) {
    if (isOpening(turns[index].reply)) scene = index;
  }
  if (scene < 0) return null;
  for (let index = scene + 1; index < turns.length; index += 1) {
    const reply = turns[index].reply;
    if (reply?.kind === 'scene' || reply?.kind === 'ending') break;
    if (reply?.kind === 'media' && reply.media === 'photo') return { scene, picture: index, url: reply.url };
  }
  return { scene, picture: -1, url: '' };
}

/**
 * Of the turns that answer a move, the one to show from its top: the first that is not a
 * picture. After the last move of a story that is its ending, with the card to pass on
 * under it, and not the card.
 */
export function firstSaid(turns: Turn[]): number | undefined {
  return turns.find((turn) => turn.reply && turn.reply.kind !== 'media' && turn.reply.kind !== 'none')?.seq;
}

/** The newest scene or ending among these turns: where a reader opening the screen begins. */
export function newestScene(turns: Turn[]): number | undefined {
  for (let index = turns.length - 1; index >= 0; index -= 1) {
    const kind = turns[index].reply?.kind;
    if (kind === 'scene' || kind === 'ending') return turns[index].seq;
  }
  return undefined;
}

/**
 * Whether a story has only just begun and is still owed the picture it opens under: its
 * opening is the newest scene there is, no picture has followed it, and it has none of
 * its own on the shelf. The game draws that picture after the opening's words, so a
 * screen that opened in between has to look again for it.
 */
export function owedItsPicture(turns: Turn[], art: string): boolean {
  const begun = openingOf(turns);
  return begun !== null && begun.picture < 0 && !art && turns[begun.scene].seq === newestScene(turns);
}

/** How near the foot of the page still counts as being at it. */
const AT_THE_FOOT = 24;

export default function StoryScreen() {
  const styles = useStyles();
  const colours = useColours();
  const { api, inTelegram, poke } = useSession();
  const [turns, setTurns] = useState<Turn[]>([]);
  const [fallback, setFallback] = useState({ goal: '', status: '' });
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState('');
  const [problem, setProblem] = useState('');
  // What the game says that is not a turn of the story: a refusal, a limit reached, an
  // offer. It is not in the feed, so it is shown under it, with its buttons, until the
  // next move.
  const [aside, setAside] = useState<Reply | null>(null);
  const [words, setWords] = useState('');
  // The story's own colours, as the game last said them. Not known until it has: until
  // then whatever is being worn stays on.
  const [look, setLook] = useState<Look | null | undefined>(undefined);
  useWear(look);
  // The story's own picture, where it has one: an ending stands under it.
  const [art, setArt] = useState('');
  // The faces of those the story has met, by name: one is shown under the scene that
  // introduced its person.
  const [faces, setFaces] = useState<Record<string, string>>({});
  const seen = useRef(0);
  const scroll = useRef<ComponentRef<typeof ScrollView>>(null);
  // Where each turn begins on the page, by its place in the story's order.
  const tops = useRef(new Map<number, number>());
  // The turn the reader is to be shown from its top, once it is on the page: the game's
  // answer to their move, or the newest scene as the screen opens.
  const next = useRef<number | undefined>(undefined);
  const opened = useRef(false);
  // Whether the reader is at the foot of the page. There, what arrives is followed; anywhere
  // else they are reading, and are left where they are.
  const atFoot = useRef(true);

  /**
   * A scene is read from its top. The page used to go to its foot whenever anything was
   * added: a scene longer than the screen was entered at its buttons, an ending at the
   * card under it, and a picture that arrived mid-sentence took the sentence away.
   */
  const settle = useCallback(() => {
    const view = scroll.current;
    if (!view) return;
    if (next.current !== undefined) {
      const y = tops.current.get(next.current);
      if (y === undefined) return; // not on the page yet: it is shown when it is
      next.current = undefined;
      // Where that leaves the reader, the page says as it moves. Until it has, nothing
      // that is added below takes them to the foot: they were put at the top of something.
      atFoot.current = false;
      view.scrollTo({ y, animated: opened.current });
      opened.current = true;
      return;
    }
    if (atFoot.current) view.scrollToEnd({ animated: opened.current });
  }, []);

  const refresh = useCallback(async (why: 'open' | 'move' | 'later' = 'later') => {
    const more = await api.feed(seen.current);
    seen.current = Math.max(seen.current, more.last_seq);
    // Everything in the answer is new to the screen: it was asked for from the last turn
    // the screen had.
    if (why === 'move') next.current = firstSaid(more.turns) ?? next.current;
    if (why === 'open') next.current = newestScene(more.turns);
    // Said with every answer, so the screen changes its colours as another story begins.
    // An older game says nothing of them: the quiet look.
    setLook(more.look ?? null);
    setArt(more.art ?? '');
    setFaces(more.faces ?? {});
    if (more.turns.length) {
      setTurns((old) => {
        const have = new Set(old.map((turn) => turn.seq));
        return [...old, ...more.turns.filter((turn) => !have.has(turn.seq))];
      });
    }
    return more;
  }, [api]);

  // What the game says unasked comes after a move: a card after an ending, a picture, a
  // scene that was being built. The screen looks for it a few more times, then stops.
  const following = useMemo(() => follower(refresh), [refresh]);
  useEffect(() => () => following.cancel(), [following]); // nothing is asked for after the screen is gone

  useEffect(() => {
    let live = true;
    (async () => {
      try {
        const home = await api.home();
        if (!live) return;
        setFallback({ goal: home.open?.goal ?? '', status: home.open?.status ?? '' });
        seen.current = Math.max(0, home.last_seq - RECENT);
        const found = await refresh('open');
        // A story that has only just begun may still be owed its picture: the game draws
        // it after the words. Then the screen looks again, as it does after a move.
        if (live && owedItsPicture(found.turns, found.art ?? '')) following.start();
      } catch (error) {
        if (live) setProblem(error instanceof Error ? error.message : 'Something went wrong.');
      } finally {
        if (live) setLoaded(true);
      }
    })();
    return () => {
      live = false;
    };
  }, [api, refresh, following]);

  useEffect(() => {
    // The app came back to the front, or a notification arrived: whatever the game said
    // meanwhile (the maker's answer, a reminder, a chronicle's chapters) is fetched now.
    if (poke > 0) void refresh().catch(() => undefined);
  }, [poke, refresh]);

  const act = useCallback(
    async (move: Move) => {
      setBusy(true);
      setProblem('');
      setProgress('');
      try {
        const turn = await api.move(move, setProgress);
        if (turn.reply?.dice) diceLanded(); // a roll is felt as it is read
        if (turn.reply?.open === 'plans') {
          router.navigate('/plans'); // the plans have a screen of their own
          return;
        }
        setAside(turn.seq === undefined && turn.reply && turn.reply.kind !== 'none' ? turn.reply : null);
        await refresh('move');
        following.start();
      } catch (error) {
        setProblem(error instanceof ApiError ? error.message : 'Something went wrong.');
      } finally {
        setBusy(false);
        setProgress('');
      }
    },
    [api, following, refresh],
  );

  useEffect(() => {
    // The player has acted, or been told something that is not a turn of the story (the
    // game is writing, a limit was reached, something went wrong). It is said under
    // everything, so that is where they are taken.
    if (!busy && !aside && !problem) return undefined;
    const frame = requestAnimationFrame(() => scroll.current?.scrollToEnd({ animated: true }));
    return () => cancelAnimationFrame(frame);
  }, [busy, aside, problem]);

  const now = useMemo(() => standing(turns, fallback), [turns, fallback]);
  const opens = useMemo(() => openingOf(turns), [turns]);
  const live = liveFrom(turns);
  // A scene stays reportable after it: when a card or a picture follows it, and at an ending.
  const hasScene = turns.some((turn) => turn.reply?.kind === 'scene' || turn.reply?.kind === 'ending');
  const hasEnding = turns.some((turn) => turn.reply?.kind === 'ending');

  return (
    <SafeAreaView style={styles.safe} edges={['top', 'left', 'right']}>
      {now.goal ? (
        <View style={styles.header} accessibilityRole="summary" testID="goal">
          <View style={styles.goalRow}>
            <Icon name="goal" size={18} colour={colours.accent} />
            <Text style={styles.goal}>{now.goal}</Text>
          </View>
          {now.status ? <Text style={styles.status}>{now.status}</Text> : null}
        </View>
      ) : null}
      <ScrollView
        ref={scroll}
        contentContainerStyle={styles.scroll}
        keyboardShouldPersistTaps="handled"
        scrollEventThrottle={32}
        onScroll={({ nativeEvent: at }) => {
          atFoot.current = at.contentOffset.y + at.layoutMeasurement.height >= at.contentSize.height - AT_THE_FOOT;
        }}
        onContentSizeChange={settle}>
        <View style={styles.column}>
          {!loaded ? <Busy label="Finding your place" /> : null}
          {loaded && turns.length === 0 ? (
            <Body>No story is open yet. Choose one on the Home tab, or describe a world of your own.</Body>
          ) : null}
          {turns.map((turn, index) =>
            // The picture a story opens on is drawn over its opening, and not again here.
            turn.reply && index !== opens?.picture ? (
              <View
                key={turn.seq ?? index}
                onLayout={(event) => {
                  if (turn.seq !== undefined) tops.current.set(turn.seq, event.nativeEvent.layout.y);
                  settle();
                }}>
                <ReplyView
                  reply={turn.reply}
                  absolute={(url) => api.absolute(url)}
                  token={api.token}
                  // The picture is this story's. An ending further up the page, from the
                  // story before it, does not stand under it.
                  art={opens && index < opens.scene ? '' : art}
                  look={look}
                  faces={faces}
                  opening={index === opens?.scene ? opens.url : undefined}
                  busy={busy}
                  onChoose={
                    index >= live && !inTelegram
                      ? (choice: Choice) => void act({ kind: 'tap', data: choice.data })
                      : undefined
                  }
                />
              </View>
            ) : null,
          )}
          {aside ? (
            <View testID="aside">
              <ReplyView
                reply={aside}
                absolute={(url) => api.absolute(url)}
                busy={busy}
                onChoose={inTelegram ? undefined : (choice: Choice) => void act({ kind: 'tap', data: choice.data })}
              />
            </View>
          ) : null}
          {/* Asked once, after a story has ended, and never before. */}
          {!busy ? <AskToNotify ended={hasEnding} /> : null}
          {busy ? <Busy label={progress || 'The Game Master is writing'} /> : null}
          {problem ? <Body style={styles.problem}>{problem}</Body> : null}
          {!inTelegram && !busy && hasScene ? (
            // Every scene can be reported from where it is read. The game asks whether to
            // attach the scene, and a person reads what is sent.
            <Pressable
              testID="report"
              accessibilityRole="button"
              accessibilityLabel="Report this scene"
              onPress={() => void act({ kind: 'command', name: 'report' })}>
              <Muted style={styles.report}>Report this scene</Muted>
            </Pressable>
          ) : null}
        </View>
      </ScrollView>
      {inTelegram ? (
        <View style={styles.composer}>
          <Muted>The story is played in your chat with the game.</Muted>
        </View>
      ) : (
        <View style={styles.composer}>
          <View style={styles.row}>
            <TextInput
              accessibilityLabel="Say what you do"
              testID="say"
              placeholder={prompting(turns) || 'Say what you do'}
              placeholderTextColor={colours.muted}
              style={styles.input}
              value={words}
              onChangeText={setWords}
              editable={!busy}
              onSubmitEditing={() => {
                if (words.trim()) {
                  void act({ kind: 'text', text: words.trim() });
                  setWords('');
                }
              }}
              returnKeyType="send"
            />
            <Button
              kind="accent"
              testID="send"
              label="Send"
              disabled={busy || !words.trim()}
              onPress={() => {
                void act({ kind: 'text', text: words.trim() });
                setWords('');
              }}
            />
          </View>
        </View>
      )}
    </SafeAreaView>
  );
}

const useStyles = makeStyles((colours) => ({
  safe: { flex: 1, backgroundColor: colours.background },
  header: {
    backgroundColor: colours.surface,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colours.line,
    paddingVertical: Spacing.two,
    paddingHorizontal: Spacing.three,
    gap: 2,
  },
  goalRow: { flexDirection: 'row', alignItems: 'flex-start', gap: Spacing.two },
  goal: { flex: 1, color: colours.text, fontFamily: Fonts.sansBold, fontSize: 15, lineHeight: 20 },
  status: { color: colours.muted, fontFamily: Fonts.sans, fontSize: 13, lineHeight: 18 },
  scroll: { padding: Spacing.three, alignItems: 'center' },
  column: { width: '100%', maxWidth: MaxContentWidth, gap: Spacing.three },
  problem: { color: colours.danger },
  report: { textAlign: 'center', textDecorationLine: 'underline', paddingVertical: Spacing.two },
  composer: {
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: colours.line,
    padding: Spacing.two,
    alignItems: 'center',
  },
  row: { flexDirection: 'row', gap: Spacing.two, width: '100%', maxWidth: MaxContentWidth },
  input: {
    flex: 1,
    minHeight: 48,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colours.line,
    backgroundColor: colours.surface,
    color: colours.text,
    paddingHorizontal: Spacing.three,
    fontSize: 16,
  },
}));
