/**
 * Notifications on the iPhone.
 *
 * The app does three things with them and nothing else: it asks the phone's holder
 * whether they want any (after a first ending, never before), it hands the game the
 * address the phone gives it, and it opens the story when one is tapped. What a
 * notification says is decided by the game, and is never any of a story's words.
 *
 * This is the only file that brings in the phone's notification code. It has not run on
 * a phone yet.
 */

import Constants from 'expo-constants';
import * as Notifications from 'expo-notifications';

export type PushPermission = 'granted' | 'denied' | 'ask';

export const canNotify = true;

/** The project the push service knows this app by. Set when the app is built. */
function projectId(): string {
  const extra = Constants.expoConfig?.extra as { eas?: { projectId?: string } } | undefined;
  return extra?.eas?.projectId ?? Constants.easConfig?.projectId ?? '';
}

export async function pushPermission(): Promise<PushPermission> {
  try {
    const now = await Notifications.getPermissionsAsync();
    if (now.granted) return 'granted';
    return now.canAskAgain ? 'ask' : 'denied';
  } catch {
    return 'denied';
  }
}

async function address(): Promise<string> {
  const project = projectId();
  if (!project) return ''; // a build that was given no project to be told through
  try {
    return (await Notifications.getExpoPushTokenAsync({ projectId: project })).data;
  } catch {
    return ''; // offline, or the phone's maker could not be reached: asked again next time
  }
}

export async function askToNotify(): Promise<string> {
  try {
    // Words on the screen and a sound. No number on the app's icon: nothing here counts.
    const now = await Notifications.requestPermissionsAsync({
      ios: { allowAlert: true, allowSound: true, allowBadge: false },
    });
    return now.granted ? await address() : '';
  } catch {
    return '';
  }
}

export async function pushAddress(): Promise<string> {
  return (await pushPermission()) === 'granted' ? address() : '';
}

function about(notification: Notifications.Notification): string {
  const data = notification.request.content.data as { what?: unknown } | null | undefined;
  return typeof data?.what === 'string' ? data.what : '';
}

export function whenNotified(heard: (what: string, opened: boolean) => void): () => void {
  try {
    // While the app is open, what a notification would say is already on the screen, or
    // one refresh away. Nothing is laid over the story.
    Notifications.setNotificationHandler({
      handleNotification: async () => ({
        shouldShowBanner: false,
        shouldShowList: false,
        shouldPlaySound: false,
        shouldSetBadge: false,
      }),
    });
    const arrived = Notifications.addNotificationReceivedListener((notification) =>
      heard(about(notification), false),
    );
    const tapped = Notifications.addNotificationResponseReceivedListener((response) =>
      heard(about(response.notification), true),
    );
    // The tap that opened the app, if that is how it was opened.
    const first = Notifications.getLastNotificationResponse();
    if (first) {
      heard(about(first.notification), true);
      Notifications.clearLastNotificationResponse();
    }
    return () => {
      arrived.remove();
      tapped.remove();
    };
  } catch {
    return () => undefined; // a phone that cannot say: the app works as it does without
  }
}
