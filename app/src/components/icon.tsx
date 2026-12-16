/**
 * A drawn icon, in place of an emoji: one weight, round ends, the colour of the words
 * beside it. Emoji look different on every phone, and like a chat. These are the app's own.
 * (A chat in Telegram keeps emoji: the drawn set is for the app.)
 */

import Svg, { Circle, Path, Rect } from 'react-native-svg';

import { ICONS, type IconName, type IconPart } from '@/components/icon-paths';
import { useColours } from '@/lib/look';

export type { IconName };

type Props = {
  name: IconName;
  size?: number;
  colour?: string;
  /** How heavy the line is, on the icon's own 24 grid. */
  weight?: number;
  /** Said to a screen reader. Left out, the icon is decoration beside words that say it. */
  label?: string;
};

function part(piece: IconPart, colour: string, key: number) {
  const fill = piece.solid ? colour : 'none';
  if (piece.t === 'circle') return <Circle key={key} cx={piece.cx} cy={piece.cy} r={piece.r} fill={fill} />;
  if (piece.t === 'rect') {
    return <Rect key={key} x={piece.x} y={piece.y} width={piece.width} height={piece.height} rx={piece.rx} fill={fill} />;
  }
  return <Path key={key} d={piece.d} fill={fill} />;
}

export function Icon({ name, size = 20, colour, weight = 1.7, label }: Props) {
  const colours = useColours();
  const stroke = colour ?? colours.text; // the colour of the words beside it
  const parts: readonly IconPart[] = ICONS[name] ?? ICONS.other;
  return (
    <Svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke={stroke}
      strokeWidth={weight}
      strokeLinecap="round"
      strokeLinejoin="round"
      accessible={Boolean(label)}
      accessibilityRole={label ? 'image' : undefined}
      accessibilityLabel={label}
      testID={`icon-${name}`}>
      {parts.map((piece, index) => part(piece, stroke, index))}
    </Svg>
  );
}

/** Whether a name the game sent is one of the icons drawn. */
export function isIcon(name: string): name is IconName {
  return Object.prototype.hasOwnProperty.call(ICONS, name);
}
