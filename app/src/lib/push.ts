/**
 * Notifications, where there is a phone to notify.
 *
 * This file is the web's, and a browser is told nothing by this app: not on the site, and
 * not inside Telegram, which tells its own players. The iPhone's is ``push.native.ts``, the
 * only file that brings in the phone's notification code, so the web build carries none.
 */

/** ``ask``: the phone's holder has not been asked yet. ``denied``: they said no, or cannot be asked. */
export type PushPermission = 'granted' | 'denied' | 'ask';

/** Whether this build of the app can be told anything while it is closed. */
export const canNotify = false;

export async function pushPermission(): Promise<PushPermission> {
  return 'denied';
}

/** Ask the phone's holder. Returns where this phone can be told, or '' if they said no. */
export async function askToNotify(): Promise<string> {
  return '';
}

/** Where this phone can be told, if its holder has already said yes. Asks nobody. */
export async function pushAddress(): Promise<string> {
  return '';
}

/**
 * Hear of each notification: one that arrives while the app is open (``opened`` false,
 * and nothing is shown over the app), and one the player tapped (``opened`` true).
 * Returns how to stop listening.
 */
export function whenNotified(_heard: (what: string, opened: boolean) => void): () => void {
  return () => undefined;
}
