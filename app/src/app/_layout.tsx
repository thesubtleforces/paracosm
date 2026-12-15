import '@/global.css';

import { useFonts } from 'expo-font';
import { router, Slot, usePathname } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { useEffect } from 'react';
import { StyleSheet, View } from 'react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import TableScreen from '@/app/table';
import { BottomBar } from '@/components/bottom-bar';
import { Consent } from '@/components/consent';
import { Landing } from '@/components/landing';
import { Body, Busy, Button, Screen, Title } from '@/components/ui';
import { Colors } from '@/constants/theme';
import { FONT_FILES } from '@/lib/fonts';
import { SessionProvider, useSession } from '@/lib/session';

/**
 * The site's own pages are for anyone, signed in or not. So is the page of a scene being
 * stepped into, which is nobody's session: it is opened by a pass that works once.
 */
const OPEN_PAGES = ['/terms', '/privacy', '/support', '/content', '/refunds', '/walk'];

function Gate() {
  const { state, problem, retry, inTelegram, table, tapped, clearTapped } = useSession();
  const path = usePathname();
  useEffect(() => {
    // A notification was tapped. Whatever it was about is at the player's table, which
    // the story screen shows.
    if (tapped && state === 'ready') {
      clearTapped();
      router.navigate('/story');
    }
  }, [tapped, state, clearTapped]);
  if (OPEN_PAGES.some((page) => path.startsWith(page))) return <Slot />;
  if (state === 'loading') {
    return (
      <Screen>
        <Busy label="Opening the game" />
      </Screen>
    );
  }
  if (state === 'landing') return <Landing />;
  if (state === 'consent') return <Consent />;
  if (state === 'adults') {
    return (
      <Screen>
        <Title>Paracosm is for adults</Title>
        <Body>
          {problem ||
            'Paracosm is only for adults, 18 and over. This device says the person using it is under 18, so this account cannot play.'}
        </Body>
      </Screen>
    );
  }
  if (state === 'failed') {
    return (
      <Screen>
        <Title>The game cannot be reached</Title>
        <Body>{problem}</Body>
        <Button kind="accent" label="Try again" onPress={retry} />
      </Screen>
    );
  }
  // Opened from a group's chat: that group's table, and nothing else.
  if (inTelegram && table) return <TableScreen />;
  return (
    <View style={styles.fill}>
      <View style={styles.fill}>
        <Slot />
      </View>
      <BottomBar />
    </View>
  );
}

export default function RootLayout() {
  // The two typefaces are part of the app, not fetched: they are ready in a moment, and
  // until then the ground is drawn and nothing is set in a face that is about to change.
  const [ready, failed] = useFonts(FONT_FILES);
  if (!ready && !failed) return <View style={styles.fill} />;
  return (
    <SafeAreaProvider>
      <SessionProvider>
        <View style={styles.fill}>
          <StatusBar style="light" />
          <Gate />
        </View>
      </SessionProvider>
    </SafeAreaProvider>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1, backgroundColor: Colors.background },
});
