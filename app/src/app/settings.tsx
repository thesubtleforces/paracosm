import { router } from 'expo-router';
import { useState } from 'react';
import { StyleSheet, TextInput, View } from 'react-native';

import { CardView } from '@/components/card-screen';
import { Body, Button, Card, Muted, Screen, Title } from '@/components/ui';
import { Colors, Spacing } from '@/constants/theme';
import { useSession } from '@/lib/session';

export default function SettingsScreen() {
  const { api, inTelegram, signOut } = useSession();
  const [show, setShow] = useState<'me' | 'saves' | 'deletemydata'>('me');
  const [code, setCode] = useState('');
  const [said, setSaid] = useState('');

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
          <Muted>Deleting removes your stories and your account, and stops any plan from renewing.</Muted>
          <Button label="Delete my account and everything in it" onPress={() => setShow('deletemydata')} />
          <Button label="Sign out of this device" onPress={() => void signOut()} />
        </Card>
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', gap: Spacing.two, flexWrap: 'wrap' },
  strong: { fontWeight: '700' },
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
