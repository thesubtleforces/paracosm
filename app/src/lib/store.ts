/**
 * What the app keeps on the device: its own secret, its session, and what was agreed to.
 * On a phone the secret lives in the keychain. In a browser it lives in local storage.
 */

import * as Crypto from 'expo-crypto';
import * as SecureStore from 'expo-secure-store';
import { Platform } from 'react-native';

const web = Platform.OS === 'web';

function browser(): Storage | null {
  try {
    return typeof window !== 'undefined' ? window.localStorage : null;
  } catch {
    return null; // a browser that forbids storage: the app works for this visit only
  }
}

export async function read(key: string): Promise<string | null> {
  if (web) return browser()?.getItem(key) ?? null;
  return SecureStore.getItemAsync(key);
}

export async function write(key: string, value: string): Promise<void> {
  if (web) {
    browser()?.setItem(key, value);
    return;
  }
  await SecureStore.setItemAsync(key, value);
}

export async function forget(key: string): Promise<void> {
  if (web) {
    browser()?.removeItem(key);
    return;
  }
  await SecureStore.deleteItemAsync(key);
}

/** This install's own secret: made once, never shown, and what it signs in with. */
export async function installSecret(): Promise<string> {
  const kept = await read('paracosm.install');
  if (kept && kept.length >= 32) return kept;
  const bytes = Crypto.getRandomBytes(32);
  const made = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
  await write('paracosm.install', made);
  return made;
}
