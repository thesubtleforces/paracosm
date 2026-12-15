import { useState } from 'react';
import { StyleSheet, TextInput, View } from 'react-native';

import { CardView } from '@/components/card-screen';
import { Body, Button, Muted, Screen, Title } from '@/components/ui';
import { Colors, Fonts, Spacing } from '@/constants/theme';
import { useSession } from '@/lib/session';

const ROOMS = [
  { command: 'about', label: 'Who makes this' },
  { command: 'board', label: 'The board' },
  { command: 'news', label: 'News' },
] as const;

export default function CommunityScreen() {
  const { api, inTelegram } = useSession();
  const [room, setRoom] = useState<(typeof ROOMS)[number]['command']>('about');
  const [note, setNote] = useState('');
  const [sent, setSent] = useState('');

  return (
    <Screen>
      <Title>Community</Title>
      <View style={styles.rooms}>
        {ROOMS.map((item) => (
          <Button
            key={item.command}
            kind={room === item.command ? 'accent' : 'plain'}
            label={item.label}
            onPress={() => setRoom(item.command)}
          />
        ))}
      </View>
      <CardView key={room} command={room} />
      {inTelegram ? null : (
        <View style={styles.note}>
          <Body style={styles.strong}>Tell the maker one thing</Body>
          <Muted>It goes straight to the person who makes the game, and a person answers.</Muted>
          <TextInput
            accessibilityLabel="Your note to the maker"
            placeholder="What would make this better?"
            placeholderTextColor={Colors.muted}
            style={styles.input}
            value={note}
            onChangeText={setNote}
            multiline
          />
          <Button
            kind="accent"
            label="Send it"
            disabled={!note.trim()}
            onPress={async () => {
              try {
                const turn = await api.move({ kind: 'command', name: 'feedback', text: note.trim() });
                setSent(turn.reply?.text ?? 'Sent.');
                setNote('');
              } catch (error) {
                setSent(error instanceof Error ? error.message : 'It could not be sent.');
              }
            }}
          />
          {sent ? <Muted>{sent}</Muted> : null}
        </View>
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  rooms: { flexDirection: 'row', gap: Spacing.two, flexWrap: 'wrap' },
  note: { gap: Spacing.two },
  strong: { fontFamily: Fonts.sansBold },
  input: {
    minHeight: 72,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: Colors.line,
    backgroundColor: Colors.surface,
    color: Colors.text,
    padding: Spacing.three,
    fontSize: 16,
    textAlignVertical: 'top',
  },
});
