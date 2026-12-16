import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { StyleSheet, TextInput, View } from 'react-native';

import { AppleButton } from '@/components/apple-button';
import { CardView } from '@/components/card-screen';
import { NotifySettings } from '@/components/notify-card';
import { Body, Button, Card, Muted, Screen, Title } from '@/components/ui';
import { Colors, Fonts, Spacing } from '@/constants/theme';
import { appleIdentityToken, canSignInWithApple } from '@/lib/apple';
import { useSession } from '@/lib/session';

export default function SettingsScreen() {
  const { api, inTelegram, signOut, retry } = useSession();
  const [show, setShow] = useState<'me' | 'saves' | 'deletemydata'>('me');
  const [code, setCode] = useState('');
  const [said, setSaid] = useState('');
  const [apple, setApple] = useState(false);
  const [kept, setKept] = useState('');

  useEffect(() => {
    let live = true;
    void canSignInWithApple().then((can) => live && setApple(can));
    return () => {
      live = false;
    };
  }, []);

  const keepWithApple = async () => {
    setKept('');
    try {
      const token = await appleIdentityToken(await api.appleNonce());
      if (!token) return; // they closed Apple's sheet
      const made = await api.signInApple(token);
      if (!made.found) {
        setKept('Done. This account is kept with your Apple ID. On a new phone, use this same button to find it.');
      } else if (made.stories === 'here') {
        setKept('Found your account. Your stories, your plan and your passport are here.');
        retry(); // this phone is that account now: everything is asked for afresh
      } else {
        setKept(
          'Found your account: your plan and your passport are one now. The stories begun on this phone stay on this phone, and the others stay on your other phone.',
        );
      }
    } catch (error) {
      setKept(error instanceof Error ? error.message : 'That did not work.');
    }
  };

  return (
    <Screen>
      <Title>Settings</Title>
      <View style={styles.row}>
        <Button kind={show === 'me' ? 'accent' : 'plain'} label="You" onPress={() => setShow('me')} />
        <Button kind={show === 'saves' ? 'accent' : 'plain'} label="Your stories" onPress={() => setShow('saves')} />
      </View>
      <CardView key={show} command={show} />

      {inTelegram ? null : (
        <Card>
          <Body style={styles.strong}>Join my Telegram account</Body>
          <Muted>
            Send /link to the game in Telegram and type the code it gives you here. Your plan,
            your passport and what you kept become one account. It cannot be undone.
          </Muted>
          <TextInput
            accessibilityLabel="The code from Telegram"
            placeholder="ABCD-EFGH"
            placeholderTextColor={Colors.muted}
            autoCapitalize="characters"
            style={styles.input}
            value={code}
            onChangeText={setCode}
          />
          <Button
            label="Join"
            disabled={code.replace(/[^A-Za-z0-9]/g, '').length !== 8}
            onPress={async () => {
              try {
                await api.link(code);
                setSaid('Joined. This app and your Telegram chat are one account now.');
                setCode('');
              } catch (error) {
                setSaid(error instanceof Error ? error.message : 'That did not work.');
              }
            }}
          />
          {said ? <Muted>{said}</Muted> : null}
        </Card>
      )}

      {apple && !inTelegram ? (
        <Card>
          <Body style={styles.strong}>Keep this account</Body>
          <Muted>
            Your account lives on this phone. Sign in with Apple and it can be found again
            from a new one. Apple tells the game a number that stands for you, and nothing
            else: no name, no email.
          </Muted>
          <AppleButton onPress={() => void keepWithApple()} />
          {kept ? <Muted testID="kept">{kept}</Muted> : null}
        </Card>
      ) : null}

      <NotifySettings />

      <Card>
        <Body style={styles.strong}>The small print</Body>
        <Button label="Terms" onPress={() => router.navigate('/terms')} />
        <Button label="Privacy" onPress={() => router.navigate('/privacy')} />
        <Button label="What stories may hold" onPress={() => router.navigate('/content')} />
        <Button label="Refunds" onPress={() => router.navigate('/refunds')} />
        <Button label="Help and contact" onPress={() => router.navigate('/support')} />
      </Card>

      {inTelegram ? null : (
        <Card>
          <Body style={styles.strong}>Your data</Body>
          <Muted>
            Deleting removes your stories and your account, here and on this device. A plan
            bought in Telegram stops renewing. A plan bought in the App Store is not ended by
            deleting: cancel it first, in Settings on your iPhone, under your name,
            Subscriptions.
          </Muted>
          <Button label="Delete my account and everything in it" onPress={() => setShow('deletemydata')} />
          <Button label="Sign out of this device" onPress={() => void signOut()} />
        </Card>
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', gap: Spacing.two, flexWrap: 'wrap' },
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
