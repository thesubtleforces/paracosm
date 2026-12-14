import { useEffect, useState } from 'react';
import { Linking, Platform } from 'react-native';

import { Body, Button, Muted, Screen, Title } from '@/components/ui';
import { useSession } from '@/lib/session';

/** An address a person can write to: the one the terms give, if the maker has set one. */
function address(contact: string | undefined): string {
  const given = (contact ?? '').trim();
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(given) ? given : '';
}

export default function SupportPage() {
  const { api } = useSession();
  const [contact, setContact] = useState('');
  // On a phone the app is the place: its help speaks of the app, and of nowhere else.
  const inBrowser = Platform.OS === 'web';

  useEffect(() => {
    let live = true;
    // Asking sends nothing of the visitor's: this page is for anyone, signed in or not.
    api
      .site()
      .then((site) => live && setContact(address(site.legal?.contact)))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [api]);

  return (
    <Screen>
      <Title>Help and contact</Title>
      <Body>
        The quickest way to reach the person who makes Paracosm is from inside the game. A
        person reads every note and answers.
      </Body>
      <Muted>{inBrowser ? 'In the app: ' : ''}More, then Community, then "Tell the maker one thing".</Muted>
      {inBrowser ? (
        <Muted>In Telegram: /support for help, /paysupport about a payment, /report about a scene.</Muted>
      ) : null}
      {contact ? (
        <>
          <Body>Or write to {contact}</Body>
          <Button testID="write" label={`Write to ${contact}`} onPress={() => void Linking.openURL(`mailto:${contact}`)} />
        </>
      ) : null}
      <Body>
        To report a scene: "Report this scene", under the scene
        {inBrowser ? ' in the app, or /report in Telegram' : ''}. You choose whether the scene is
        attached.
      </Body>
      <Body>
        To delete your account and everything in it: More, then Settings
        {inBrowser ? ' in the app, or /deletemydata in Telegram' : ''}.
      </Body>
      <Muted>
        If you are in crisis, please contact your local emergency number or a crisis line
        where you live. The game is a story, and cannot help the way a person can.
      </Muted>
    </Screen>
  );
}
