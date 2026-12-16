/**
 * The two places the app speaks of notifications: once, after a story has ended, to ask;
 * and in Settings, to turn them on or off. Nowhere else, and never at first launch.
 */

import { useEffect, useState } from 'react';
import { Linking, StyleSheet } from 'react-native';

import { Body, Button, Card, Muted } from '@/components/ui';
import type { PushState } from '@/lib/api';
import { askToNotify, canNotify, type PushPermission, pushPermission } from '@/lib/push';
import { useSession } from '@/lib/session';
import { read, write } from '@/lib/store';
import { Fonts } from '@/constants/theme';

const ASKED = 'paracosm.push.asked';

export const WHAT_IT_TELLS =
  'This phone can be told three things, and nothing else: that the maker has answered a note of yours, ' +
  'that a chronicle you asked for is ready, and, once in a while, that a story has been left waiting. ' +
  "None of a story's words are ever in a notification.";

/** Asked once, and only once a story has ended. Saying yes also asks for the reminders. */
export function AskToNotify({ ended }: { ended: boolean }) {
  const { api, inTelegram } = useSession();
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!ended || !canNotify || inTelegram) return undefined;
    let live = true;
    (async () => {
      if ((await read(ASKED)) === '1') return;
      if ((await pushPermission()) !== 'ask') return; // already answered, on the phone itself
      const state = await api.pushState();
      if (live && state.open && !state.on) setShow(true);
    })().catch(() => undefined);
    return () => {
      live = false;
    };
  }, [api, ended, inTelegram]);

  if (!show) return null;

  const answer = async (yes: boolean) => {
    setBusy(true);
    try {
      await write(ASKED, '1'); // whatever they say, this card does not come back
      if (yes) {
        const address = await askToNotify();
        if (address) await api.pushOn(address, true);
      }
    } catch {
      // It can be turned on from Settings whenever they like.
    } finally {
      setBusy(false);
      setShow(false);
    }
  };

  return (
    <Card>
      <Body style={styles.strong}>Hear from the game?</Body>
      <Muted>
        {WHAT_IT_TELLS} Reminders can be stopped on their own, and all of it turned off, in Settings.
      </Muted>
      <Button
        kind="accent"
        testID="notify-yes"
        label="Turn on notifications"
        disabled={busy}
        onPress={() => void answer(true)}
      />
      <Button testID="notify-no" label="Not now" disabled={busy} onPress={() => void answer(false)} />
    </Card>
  );
}

/** Settings: whether this phone is told anything, and the one button that changes it. */
export function NotifySettings() {
  const { api, inTelegram } = useSession();
  const [state, setState] = useState<PushState | null>(null);
  const [permission, setPermission] = useState<PushPermission>('ask');
  const [said, setSaid] = useState('');

  useEffect(() => {
    if (!canNotify || inTelegram) return undefined;
    let live = true;
    void Promise.all([api.pushState(), pushPermission()])
      .then(([now, allowed]) => {
        if (!live) return;
        setState(now);
        setPermission(allowed);
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [api, inTelegram]);

  // Shown only where there is a phone to tell and the game tells phones anything.
  if (!canNotify || inTelegram || !state?.open) return null;
  const on = state.on && permission === 'granted';

  const turnOn = async () => {
    setSaid('');
    try {
      if (permission === 'denied') {
        setSaid("Notifications for Paracosm are turned off in this phone's own Settings. Turn them on there first.");
        return;
      }
      const address = await askToNotify();
      setPermission(await pushPermission());
      if (!address) {
        setSaid('Nothing was turned on.');
        return;
      }
      setState(await api.pushOn(address));
      setSaid('On. This phone will be told.');
    } catch (error) {
      setSaid(error instanceof Error ? error.message : 'That did not work.');
    }
  };

  const turnOff = async () => {
    setSaid('');
    try {
      setState(await api.pushOff());
      setSaid('Off. This phone will be told nothing.');
    } catch (error) {
      setSaid(error instanceof Error ? error.message : 'That did not work.');
    }
  };

  return (
    <Card>
      <Body style={styles.strong}>Notifications</Body>
      <Muted>{WHAT_IT_TELLS}</Muted>
      <Muted testID="notify-state">
        {on
          ? state.reminders
            ? 'They are on, with reminders. Reminders are stopped above, under You.'
            : 'They are on, without reminders. Reminders are started above, under You.'
          : 'They are off.'}
      </Muted>
      {on ? (
        <Button testID="notify-off" label="Turn off notifications" onPress={() => void turnOff()} />
      ) : (
        <Button testID="notify-on" label="Turn on notifications" onPress={() => void turnOn()} />
      )}
      {!on && permission === 'denied' ? (
        <Button label="Open this phone's Settings" onPress={() => void Linking.openSettings()} />
      ) : null}
      {said ? <Muted testID="notify-said">{said}</Muted> : null}
    </Card>
  );
}

const styles = StyleSheet.create({
  strong: { fontFamily: Fonts.sansBold },
});
