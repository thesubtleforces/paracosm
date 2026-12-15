/**
 * One reply from the game, drawn. A scene is its dice, its words and what stands under
 * them; a card or a notice is its words; a picture is a picture. Choices are buttons.
 */

import { Linking, StyleSheet, Text, View } from 'react-native';

import { Clip, Picture, Voice } from '@/components/media';
import { RollBar } from '@/components/roll-bar';
import { Body, Button, Card, Epigraph, Muted } from '@/components/ui';
import { Colors, Spacing } from '@/constants/theme';
import type { Choice, Reply } from '@/lib/api';

type Props = {
  reply: Reply;
  /** Where a picture's relative address is made whole. */
  absolute?: (url: string) => string;
  /** The player's sign-in, for a picture the game keeps for them alone. */
  token?: string;
  /** Given when this reply's choices can still be taken. */
  onChoose?: (choice: Choice) => void;
  busy?: boolean;
};

export function isStory(reply: Reply): boolean {
  return reply.kind === 'scene' || reply.kind === 'ending';
}

/**
 * What a player should know of a choice before tapping it, under its words: the chance
 * that it works and what it risks. Nothing for a choice that is not rolled for: it
 * simply works.
 */
export function choiceOdds(choice: Choice): string {
  const parts: string[] = [];
  if (choice.chance != null) parts.push(`${choice.chance}%`);
  if (choice.risk) parts.push(`risks ${choice.risk}`);
  return parts.join(' · ');
}

export function ReplyView({ reply, absolute = (url) => url, token = '', onChoose, busy }: Props) {
  if (reply.kind === 'none') return null;
  if (reply.kind === 'media') {
    const uri = absolute(reply.url);
    return (
      <Card>
        {reply.media === 'photo' ? (
          <Picture uri={uri} token={token} label={reply.text || 'A picture of the scene'} />
        ) : reply.media === 'voice' ? (
          <Voice uri={uri} />
        ) : (
          <Clip uri={uri} />
        )}
        {reply.text ? <Body>{reply.text}</Body> : null}
      </Card>
    );
  }
  const story = isStory(reply);
  return (
    <Card style={story ? styles.scene : undefined}>
      {reply.roll ? (
        <RollBar roll={reply.roll} />
      ) : reply.dice ? (
        <Muted style={styles.dice}>{reply.dice}</Muted>
      ) : null}
      {reply.kind === 'ending' && reply.title ? <Text style={styles.heading}>{reply.title}</Text> : null}
      {reply.epigraph ? <Epigraph>{reply.epigraph}</Epigraph> : null}
      <Body style={reply.kind === 'sheet' ? styles.sheet : undefined}>{reply.text}</Body>
      {reply.hero ? <Muted>{reply.hero}</Muted> : null}
      {reply.goal ? <Text style={styles.goal}>{reply.goal}</Text> : null}
      {reply.kind === 'ending' && reply.stats ? <Muted>{reply.stats}</Muted> : null}
      {reply.round ? <Muted>{reply.round}</Muted> : null}
      {reply.hint ? <Muted style={styles.dice}>{reply.hint}</Muted> : null}
      {onChoose && reply.choices.length > 0 ? (
        <View style={styles.choices}>
          {reply.choices.map((choice) => (
            <Button
              key={choice.key + choice.label}
              testID={`choice-${choice.key}`}
              disabled={busy}
              label={`${choice.emoji} ${choice.label}`.trim()}
              detail={choiceOdds(choice)}
              onPress={() => (choice.url ? void Linking.openURL(choice.url) : onChoose(choice))}
            />
          ))}
        </View>
      ) : null}
    </Card>
  );
}

const styles = StyleSheet.create({
  scene: { borderLeftWidth: 3, borderLeftColor: Colors.accent },
  dice: { fontStyle: 'italic' },
  heading: { color: Colors.text, fontSize: 18, fontWeight: '700' },
  goal: { color: Colors.accent, fontSize: 15, fontWeight: '700' },
  sheet: { fontFamily: 'monospace', fontSize: 14 },
  choices: { gap: Spacing.two, marginTop: Spacing.two },
});
