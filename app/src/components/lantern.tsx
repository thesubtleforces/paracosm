/**
 * The Game Master's face: a lantern in the mark's own archway. No person, the light that
 * goes ahead of you. It stands beside what the Game Master says outside a story, and it
 * is brighter when the move is yours.
 */

import { useId } from 'react';
import Svg, { Circle, Defs, Path, RadialGradient, Rect, Stop } from 'react-native-svg';

import { useColours } from '@/lib/look';

type Props = {
  size: number;
  /** Dimmed: the Game Master is writing, and the move is not yours yet. */
  dim?: boolean;
  round?: boolean;
  /** The ground it stands on. Left out: the worn look's own. ``null``: none. */
  tile?: string | null;
};

const INK = '#11131A';
const FLAME = '#FFF6D8';

export function Lantern({ size, dim = false, round = false, tile }: Props) {
  const colours = useColours();
  const glow = `lantern-${useId().replace(/[^a-zA-Z0-9]/g, '')}`;
  const light = colours.accent;
  const ground = tile === undefined ? colours.tile : tile;
  return (
    <Svg width={size} height={size} viewBox="0 0 120 120" opacity={dim ? 0.55 : 1} testID="lantern">
      <Defs>
        <RadialGradient id={glow} cx="0.5" cy="0.56" r="0.6">
          <Stop offset="0" stopColor={light} stopOpacity={0.9} />
          <Stop offset="0.5" stopColor={light} stopOpacity={0.3} />
          <Stop offset="1" stopColor={light} stopOpacity={0.06} />
        </RadialGradient>
      </Defs>
      {ground ? round ? <Circle cx={60} cy={60} r={60} fill={ground} /> : <Rect width={120} height={120} rx={27} fill={ground} /> : null}
      <Path d="M30,96 V54 A30,30 0 0 1 90,54 V96 Z" fill={`url(#${glow})`} />
      <Path d="M30,96 V54 A30,30 0 0 1 90,54 V96" fill="none" stroke={light} strokeOpacity={0.5} strokeWidth={2} />
      <Path d="M60,24 V44" fill="none" stroke={INK} strokeWidth={2} />
      <Path d="M53,50 A7,7 0 0 1 67,50" fill="none" stroke={INK} strokeWidth={2.4} />
      <Path d="M49,50 H71 L68,55 H52 Z" fill={INK} />
      <Rect x={51} y={55} width={18} height={22} rx={3} fill={FLAME} />
      <Path d="M57,55 V77 M63,55 V77" fill="none" stroke={INK} strokeOpacity={0.55} strokeWidth={1.4} />
      <Path d="M49,77 H71 L69,82 H51 Z" fill={INK} />
    </Svg>
  );
}
