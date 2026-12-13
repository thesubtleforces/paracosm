/**
 * What the game feels like in the hand. One thing only: a roll of the dice is felt.
 * In a browser there is nothing to feel with, and nothing happens.
 */

import * as Haptics from 'expo-haptics';
import { Platform } from 'react-native';

/** The dice have landed. */
export function diceLanded(): void {
  if (Platform.OS === 'web') return;
  // A phone that cannot do this, or has it turned off, is no reason to trouble anyone.
  void Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Medium).catch(() => undefined);
}
