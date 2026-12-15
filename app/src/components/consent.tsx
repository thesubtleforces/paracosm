/**
 * The first screen, once. It says an AI writes the story, names who the player's words
 * are sent to, and asks for agreement and for their age in one tap, before anything is
 * sent anywhere.
 *
 * Two lines of a story come first, as they do everywhere the game is met. What is asked
 * and what is promised is said plainly, with nobody in character: the Game Master speaks
 * on the next screen.
 */

import { router } from 'expo-router';

import { Body, Button, Card, Epigraph, Muted, Name, Screen } from '@/components/ui';
import { useSession } from '@/lib/session';
import { frontWords } from '@/lib/words';

export function Consent() {
  const { agree, site } = useSession();
  const words = frontWords(site?.words);
  return (
    <Screen>
      <Name word={words.word} />
      <Epigraph>{words.opening}</Epigraph>
      <Body testID="promise">{words.promise}</Body>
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
        label="Sit down (I agree, and I am 18 or over)"
        onPress={() => void agree()}
      />
      <Button label="Read the terms" onPress={() => router.navigate('/terms')} />
      <Button label="Read the privacy notice" onPress={() => router.navigate('/privacy')} />
    </Screen>
  );
}
