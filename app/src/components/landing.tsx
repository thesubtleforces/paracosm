/**
 * The front page, for a visitor the game is not open to here: what the game is, and how
 * to get in. Nothing is asked of them and nothing of theirs is sent.
 *
 * It does not describe the game, it begins one: two lines of a story, then the Game
 * Master, then the promise. The words are the game's own (it sends them), so the page
 * says what the first message in a chat says.
 *
 * In a browser it says where the game can be played. On a phone the app is the place, so
 * it says the app is opening by invitation and takes one: an invitation that arrives as a
 * web link cannot open an app, so its code is pasted here.
 */

import { router } from 'expo-router';
import { useState } from 'react';
import { Linking, Platform, StyleSheet, TextInput } from 'react-native';

import { Body, Button, Card, Epigraph, Muted, Name, Said, Screen } from '@/components/ui';
import { Colors, Fonts, Spacing } from '@/constants/theme';
import { useSession } from '@/lib/session';
import { frontWords } from '@/lib/words';

function Invitation() {
  const { invite } = useSession();
  const [words, setWords] = useState('');
  const [unread, setUnread] = useState(false);
  return (
    <Card>
      <Body style={styles.strong}>Have an invitation?</Body>
      <Muted>
        The app is opening to a few players at a time. If you were sent an invitation, paste it
        here: the code, or the whole link it came in.
      </Muted>
      <TextInput
        accessibilityLabel="Your invitation"
        testID="invitation"
        placeholder="inv-..."
        placeholderTextColor={Colors.muted}
        autoCapitalize="none"
        autoCorrect={false}
        style={styles.input}
        value={words}
        onChangeText={(text) => {
          setWords(text);
          setUnread(false);
        }}
      />
      <Button
        kind="accent"
        testID="use-invitation"
        label="Use this invitation"
        disabled={!words.trim()}
        onPress={() => setUnread(!invite(words))}
      />
      {unread ? (
        <Muted testID="invitation-note">
          There is no invitation in that. An invitation begins inv- and is all one piece.
        </Muted>
      ) : null}
    </Card>
  );
}

export function Landing() {
  const { site, problem } = useSession();
  // In the app itself, nobody is sent anywhere else to play.
  const inBrowser = Platform.OS === 'web';
  const telegram = inBrowser ? (site?.telegram ?? '') : '';
  const iphone = inBrowser ? (site?.ios ?? '') : '';
  const words = frontWords(site?.words);
  return (
    <Screen>
      <Name word={words.word} />
      <Epigraph>{words.opening}</Epigraph>
      <Said testID="front-welcome">{words.welcome}</Said>
      <Card>
        <Body testID="promise" style={styles.strong}>
          {words.promise}
        </Body>
        <Body>
          {words.promise_more} Take a story from the shelf, or describe a world of your own.
          Your first takes about ten minutes.
        </Body>
        <Muted>{words.plain}</Muted>
      </Card>
      {problem ? <Body testID="landing-note">{problem}</Body> : null}
      {inBrowser ? null : <Invitation />}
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
      {inBrowser && !telegram && !iphone ? <Body>The game is not open yet.</Body> : null}
      <Button label="Terms" onPress={() => router.navigate('/terms')} />
      <Button label="Privacy" onPress={() => router.navigate('/privacy')} />
      <Button label="Help and contact" onPress={() => router.navigate('/support')} />
    </Screen>
  );
}

const styles = StyleSheet.create({
  strong: { fontFamily: Fonts.sansBold },
  input: {
    minHeight: 48,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: Colors.line,
    backgroundColor: Colors.background,
    color: Colors.text,
    paddingHorizontal: Spacing.three,
    fontSize: 16,
  },
});
