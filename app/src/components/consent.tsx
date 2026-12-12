/**
 * The first screen, once. It says an AI writes the story, names who the player's words
 * are sent to, and asks for agreement and for their age in one tap, before anything is
 * sent anywhere.
 */

import { router } from 'expo-router';

import { Body, Button, Card, Muted, Screen, Title } from '@/components/ui';
import { useSession } from '@/lib/session';

export function Consent() {
  const { agree } = useSession();
  return (
    <Screen>
      <Title>Paracosm</Title>
      <Body>
        A Game Master at your table. It rolls real dice, it plays fair, and every story has an
        ending.
      </Body>
      <Card>
        <Body>An AI writes the story.</Body>
        <Muted>
          What you type or tap is sent to the AI services that write the next scene (Anthropic,
          and the model hosts reached through OpenRouter), without your name. If you turn
          pictures or voice on, a description of the scene is sent to fal to make them.
          Nothing is sold, and nothing is used for advertising.
        </Muted>
        <Muted>Stories can turn dark. This game is for adults.</Muted>
      </Card>
      <Button
        kind="accent"
        testID="agree"
        label="I agree, and I am 18 or over"
        onPress={() => void agree()}
      />
      <Button label="Read the terms" onPress={() => router.navigate('/terms')} />
      <Button label="Read the privacy notice" onPress={() => router.navigate('/privacy')} />
    </Screen>
  );
}
