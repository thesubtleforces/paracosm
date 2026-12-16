/**
 * An invitation, on a phone.
 *
 * In a browser an invitation is a link: the code rides in the address (`/?s=inv-...`). The
 * iPhone app is not opened by a web link, so it takes the same code two other ways: from a
 * link of its own (`paracosm://?s=inv-...`), or pasted into its first screen.
 */

import { Linking } from 'react-native';

/**
 * What the person pasted, tidied to the code alone. Whoever invited them may have sent the
 * bare code, the link for a browser or the link for Telegram: the code is in all three.
 */
export function pastedCode(text: string): string {
  const found = /inv-[A-Za-z0-9_-]{1,60}/.exec(text.trim());
  return found ? found[0] : '';
}

/** The code the app was opened with, from a link of its own. Nothing if there was none. */
export async function openedCode(): Promise<string> {
  try {
    const opened = (await Linking.getInitialURL()) ?? '';
    const found = /[?&]s=([A-Za-z0-9_-]{1,64})(?:[&#]|$)/.exec(opened);
    return found ? found[1] : '';
  } catch {
    return '';
  }
}
