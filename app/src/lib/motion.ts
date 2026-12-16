/**
 * Whether the device asks for less movement.
 *
 * Little here moves: a picture comes up in an arch that stood waiting for it. Where the
 * person has asked their phone or browser for less motion, it is simply there.
 */

import { useEffect, useState } from 'react';
import { AccessibilityInfo } from 'react-native';

export function useLessMotion(): boolean {
  const [less, setLess] = useState(false);
  useEffect(() => {
    let live = true;
    AccessibilityInfo.isReduceMotionEnabled()
      .then((asked) => {
        if (live && asked) setLess(true);
      })
      .catch(() => undefined);
    const heard = AccessibilityInfo.addEventListener('reduceMotionChanged', (asked) => {
      if (live) setLess(asked);
    });
    return () => {
      live = false;
      heard.remove();
    };
  }, []);
  return less;
}
