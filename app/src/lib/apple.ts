/**
 * Two things only an iPhone can say: who its holder is at Apple, and what age its holder
 * has declared. Both are asked of the phone itself; the app keeps neither answer.
 *
 * On the web, and on a phone too old to say, each of these answers "cannot be known",
 * and the app carries on as it would without them. Neither has run on a phone yet.
 */

import * as AgeRange from 'expo-age-range';
import * as AppleAuthentication from 'expo-apple-authentication';
import { Platform } from 'react-native';

export async function canSignInWithApple(): Promise<boolean> {
  if (Platform.OS !== 'ios') return false;
  try {
    return await AppleAuthentication.isAvailableAsync();
  } catch {
    return false;
  }
}

/**
 * Ask Apple who this is. Returns Apple's signed answer, or '' if they closed the sheet.
 * Nothing but the answer is asked for: no name and no email. ``nonce`` comes from the
 * game, and makes the answer good for this install alone.
 */
export async function appleIdentityToken(nonce: string): Promise<string> {
  try {
    const made = await AppleAuthentication.signInAsync({ requestedScopes: [], nonce });
    return made.identityToken ?? '';
  } catch (error) {
    if ((error as { code?: string }).code === 'ERR_REQUEST_CANCELED') return '';
    throw new Error('Apple could not sign you in just now.');
  }
}

/**
 * What the phone says of its holder's age, where the law has apps ask.
 *
 * ``adult``: 18 or over. ``minor``: under 18, with the lower end of the range it gave.
 * ``unknown``: the law does not have the app ask here, or the holder chose not to say, or
 * this phone cannot say. Unknown changes nothing: the player's own word stands.
 */
export type DeclaredAge = { is: 'adult' } | { is: 'minor'; lower: number } | { is: 'unknown' };

export async function declaredAge(): Promise<DeclaredAge> {
  if (Platform.OS !== 'ios') return { is: 'unknown' };
  try {
    // Apple says whether a law that asks for this applies to the account's region. Only
    // then is anyone asked anything.
    if ((await AgeRange.isEligibleForAgeFeaturesAsync()) !== true) return { is: 'unknown' };
    const range = await AgeRange.requestAgeRangeAsync({ threshold1: 18 });
    if (typeof range.lowerBound === 'number' && range.lowerBound >= 18) return { is: 'adult' };
    if (typeof range.upperBound === 'number' && range.upperBound < 18) {
      return { is: 'minor', lower: Math.max(0, range.lowerBound ?? 0) };
    }
    return { is: 'unknown' };
  } catch {
    return { is: 'unknown' }; // they chose not to say, or it is not available here
  }
}
