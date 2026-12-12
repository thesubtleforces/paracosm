/**
 * The site's front page, for a visitor the game is not open to here: what the game is,
 * and where it can be played. Nothing is asked of them and nothing of theirs is sent.
 */

import { router } from 'expo-router';
import { Linking } from 'react-native';

import { Body, Button, Card, Muted, Screen, Title } from '@/components/ui';
import { useSession } from '@/lib/session';

export function Landing() {
  const { site, problem } = useSession();
  const telegram = site?.telegram ?? '';
  const iphone = site?.ios ?? '';
  return (
    <Screen>
      <Title>Paracosm</Title>
      <Body>
        A Game Master at your table. It rolls real dice, it plays fair, and every story has an
        ending.
      </Body>
      <Card>
        <Body>
          Choose a world, or describe one of your own. Play by tapping a choice or by saying
          what you do. A first story takes about ten minutes.
        </Body>
        <Muted>An AI writes the story. This game is for adults.</Muted>
      </Card>
      {problem ? <Body testID="landing-note">{problem}</Body> : null}
      {telegram ? (
        <Button
          kind="accent"
          testID="play-telegram"
          label="Play in Telegram"
          onPress={() => void Linking.openURL(telegram)}
        />
      ) : null}
      {iphone ? (
        <Button
          kind={telegram ? 'plain' : 'accent'}
          testID="get-iphone"
          label="Get it for iPhone"
          onPress={() => void Linking.openURL(iphone)}
        />
      ) : null}
      {!telegram && !iphone ? <Body>The game is not open yet.</Body> : null}
      <Button label="Terms" onPress={() => router.navigate('/terms')} />
      <Button label="Privacy" onPress={() => router.navigate('/privacy')} />
      <Button label="Help and contact" onPress={() => router.navigate('/support')} />
    </Screen>
  );
}
