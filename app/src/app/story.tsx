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

  const refresh = useCallback(async () => {
    const more = await api.feed(seen.current);
    seen.current = Math.max(seen.current, more.last_seq);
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
        await refresh();
      } catch (error) {
        if (live) setProblem(error instanceof Error ? error.message : 'Something went wrong.');
      } finally {
        if (live) setLoaded(true);
      }
    })();
    return () => {
      live = false;
    };
  }, [api, refresh]);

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
        await refresh();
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

  const now = useMemo(() => standing(turns, fallback), [turns, fallback]);
  const live = liveFrom(turns);
  const last = turns[turns.length - 1]?.reply;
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
        onContentSizeChange={() => scroll.current?.scrollToEnd({ animated: true })}>
        <View style={styles.column}>
          {!loaded ? <Busy label="Finding your place" /> : null}
          {loaded && turns.length === 0 ? (
            <Body>No story is open yet. Choose one on the Home tab, or describe a world of your own.</Body>
          ) : null}
          {turns.map((turn, index) =>
            turn.reply ? (
              <ReplyView
                key={turn.seq ?? index}
                reply={turn.reply}
                absolute={(url) => api.absolute(url)}
                token={api.token}
                art={art}
                look={look}
                faces={faces}
                busy={busy}
                onChoose={
                  index >= live && !inTelegram
                    ? (choice: Choice) => void act({ kind: 'tap', data: choice.data })
                    : undefined
                }
              />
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
              placeholder={last?.placeholder || last?.say || 'Say what you do'}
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
