/**
 * A picture the game keeps for one player is fetched with their sign-in, because it is
 * theirs alone. Everything else is fetched as any picture is.
 */

import { useEffect, useState } from 'react';
import { type ImageSourcePropType, Platform } from 'react-native';

/** Pictures at this address are a player's own, and are asked for as that player. */
const KEPT = '/v1/kept/';

/** What to hand the picture, or null while a browser is still fetching it. */
export function usePictureSource(uri: string, token: string): ImageSourcePropType | null {
  const own = uri.includes(KEPT);
  const [fetched, setFetched] = useState('');

  useEffect(() => {
    // A browser's own picture tag cannot say who is asking, so the picture is fetched
    // with the sign-in and shown from memory. A phone's can, and needs none of this.
    if (!own || Platform.OS !== 'web' || !token) return undefined;
    let live = true;
    let made = '';
    fetch(uri, { headers: { Authorization: `Bearer ${token}` } })
      .then((answer) => (answer.ok ? answer.blob() : Promise.reject(new Error('gone'))))
      .then((blob) => {
        made = URL.createObjectURL(blob);
        if (live) setFetched(made);
        else URL.revokeObjectURL(made);
      })
      .catch(() => undefined);
    return () => {
      live = false;
      if (made) URL.revokeObjectURL(made);
    };
  }, [uri, token, own]);

  if (!own) return { uri };
  if (Platform.OS === 'web') return fetched ? { uri: fetched } : null;
  return { uri, headers: { Authorization: `Bearer ${token}` } };
}
