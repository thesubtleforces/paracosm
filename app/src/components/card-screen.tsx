/**
 * A screen that asks the game one thing and shows what it answers: the passport, the
 * board, the plans, the shelf. The game answers the app in the same words it uses in
 * Telegram, so these screens need no code of their own for what they show.
 */

import { router } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';
import { StyleSheet, TextInput, View } from 'react-native';

import { isStory, ReplyView } from '@/components/reply-view';
import { Body, Busy, Button } from '@/components/ui';
import { Colors, Spacing } from '@/constants/theme';
import type { Choice, Move, Reply } from '@/lib/api';
import { useSession } from '@/lib/session';

export function useAsk() {
  const { api, wipe } = useSession();
  const [reply, setReply] = useState<Reply | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');

  const ask = useCallback(
    async (move: Move) => {
      setBusy(true);
      setProblem('');
      try {
        const turn = await api.move(move);
        if (turn.reply && isStory(turn.reply)) {
          router.navigate('/story'); // a story began or went on: that is the story screen's
          return;
        }
        if (turn.reply?.open === 'plans') {
          router.navigate('/plans'); // the plans have a screen of their own
          return;
        }
        if (turn.reply?.open === 'deleted') {
          // The account is gone from the game. Nothing of it stays on this device either:
          // not the sign-in, not the install's own secret, not what was agreed to.
          await wipe();
          router.navigate('/');
          return;
        }
        if (turn.reply) setReply(turn.reply);
      } catch (error) {
        setProblem(error instanceof Error ? error.message : 'Something went wrong.');
      } finally {
        setBusy(false);
      }
    },
    [api, wipe],
  );
  return { reply, busy, problem, ask, clear: () => setReply(null) };
}

export function CardView({ command, text }: { command: string; text?: string }) {
  const { api, inTelegram } = useSession();
  const { reply, busy, problem, ask } = useAsk();
  const [words, setWords] = useState('');

  useEffect(() => {
    if (!inTelegram) void ask({ kind: 'command', name: command, text });
  }, [ask, command, text, inTelegram]);

  if (inTelegram) return <Body>In Telegram, ask for this in your chat with the game: /{command}</Body>;
  return (
    <View style={styles.wrap}>
      {problem ? <Body style={styles.problem}>{problem}</Body> : null}
      {reply ? (
        <ReplyView
          reply={reply}
          absolute={(url) => api.absolute(url)}
          busy={busy}
          onChoose={(choice: Choice) => void ask({ kind: 'tap', data: choice.data })}
        />
      ) : null}
      {reply?.ask ? (
        <View style={styles.wrap}>
          <TextInput
            accessibilityLabel={reply.placeholder || 'Your answer'}
            placeholder={reply.placeholder || 'Type here'}
            placeholderTextColor={Colors.muted}
            style={styles.input}
            value={words}
            onChangeText={setWords}
            multiline
          />
          <Button
            kind="accent"
            label="Send"
            disabled={busy || !words.trim()}
            onPress={() => {
              void ask({ kind: 'text', text: words.trim() });
              setWords('');
            }}
          />
        </View>
      ) : null}
      {busy ? <Busy /> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { gap: Spacing.two },
  problem: { color: Colors.danger },
  input: {
    minHeight: 48,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: Colors.line,
    backgroundColor: Colors.surface,
    color: Colors.text,
    padding: Spacing.three,
    fontSize: 16,
  },
});
