import { router } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';
import { Image, Pressable, StyleSheet, TextInput, View } from 'react-native';

import { Body, Busy, Button, Card, Muted, Screen, Title } from '@/components/ui';
import { Colors, Spacing } from '@/constants/theme';
import type { Home, Move } from '@/lib/api';
import { useSession } from '@/lib/session';

export default function HomeScreen() {
  const { api, inTelegram, takeCode } = useSession();
  const [home, setHome] = useState<Home | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const [idea, setIdea] = useState('');

  const begin = useCallback(
    async (move: Move) => {
      setBusy(true);
      setProblem('');
      try {
        await api.move(move);
        router.navigate('/story');
      } catch (error) {
        setProblem(error instanceof Error ? error.message : 'Something went wrong.');
      } finally {
        setBusy(false);
      }
    },
    [api],
  );

  useEffect(() => {
    let live = true;
    (async () => {
      try {
        const found = await api.home();
        if (!live) return;
        setHome(found);
        const code = inTelegram ? '' : takeCode();
        // Opened from a card someone passed on: go straight to what it opens.
        if (code) void begin({ kind: 'start', payload: code });
      } catch (error) {
        if (live) setProblem(error instanceof Error ? error.message : 'Something went wrong.');
      }
    })();
    return () => {
      live = false;
    };
  }, [api, begin, inTelegram, takeCode]);

  if (!home) return <Screen>{problem ? <Body>{problem}</Body> : <Busy label="Looking at the shelf" />}</Screen>;
  return (
    <Screen>
      <Title>Paracosm</Title>
      <Muted>{home.words.welcome}</Muted>
      {problem ? <Body style={styles.problem}>{problem}</Body> : null}
      {home.open ? (
        <Card>
          <Muted>Your story</Muted>
          <Body style={styles.strong}>{home.open.title}</Body>
          <Body style={styles.goal}>🎯 {home.open.goal}</Body>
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
              <Muted>
                🗓 The Daily · {home.daily.serial}, chapter {home.daily.chapter}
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
          <Body style={styles.strong}>Choose a story</Body>
          {home.worlds.map((world) => (
            <Pressable
              key={world.id}
              accessibilityRole="button"
              accessibilityLabel={`Begin ${world.title}`}
              testID={`world-${world.id}`}
              disabled={busy}
              onPress={() => void begin({ kind: 'tap', data: world.data })}>
              <Card style={styles.world}>
                {world.art ? (
                  <Image source={{ uri: api.absolute(world.art) }} style={styles.art} accessibilityLabel="" />
                ) : null}
                <View style={styles.worldText}>
                  <Body style={styles.strong}>
                    {world.emoji} {world.title}
                  </Body>
                  <Muted>{world.pitch}</Muted>
                </View>
              </Card>
            </Pressable>
          ))}
          <Card>
            <Body style={styles.strong}>✨ Or build your own world</Body>
            <Muted>
              Describe it in a sentence or two. Your own idea, or something in the spirit of a
              story you love.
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
  strong: { fontWeight: '700' },
  goal: { color: Colors.accent },
  world: { padding: 0, overflow: 'hidden' },
  worldText: { padding: Spacing.three, gap: Spacing.one },
  art: { width: '100%', aspectRatio: 16 / 9, backgroundColor: Colors.raised },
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
