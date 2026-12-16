/**
 * The controls of a world being stepped into, in a browser: a stick to walk with, a stick
 * to look with, and buttons that are held.
 *
 * They are the browser's own elements and listen to its pointers directly, because a
 * scene is steered with two thumbs at once: one walks while the other looks. Each stick
 * keeps the pointer that came down on it until that pointer lifts, so a thumb that slides
 * off its stick still steers, and the other thumb's stick never hears it.
 */

import { createElement, type CSSProperties, type PointerEvent, useRef, useState } from 'react';

import { Colors } from '@/constants/theme';

import type { HoldProps, StickProps } from './walk-pads';

export type { HoldProps, StickProps } from './walk-pads';

const SIZE = 132; // across the whole stick
const REACH = 40; // how far its knob travels from the middle
const KNOB = 52;

const untouchable: CSSProperties = {
  touchAction: 'none',
  userSelect: 'none',
  WebkitUserSelect: 'none',
  WebkitTouchCallout: 'none',
  WebkitTapHighlightColor: 'transparent',
};

export function Stick({ id, label, onMove }: StickProps) {
  const holding = useRef<number | null>(null);
  const [knob, setKnob] = useState({ x: 0, y: 0 });

  const read = (event: PointerEvent<HTMLDivElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    const dx = event.clientX - (box.left + box.width / 2);
    const dy = event.clientY - (box.top + box.height / 2);
    const far = Math.hypot(dx, dy);
    const short = far > REACH ? REACH / far : 1;
    setKnob({ x: dx * short, y: dy * short });
    onMove(dx, dy);
  };
  const letGo = (event: PointerEvent<HTMLDivElement>) => {
    if (holding.current !== event.pointerId) return;
    holding.current = null;
    setKnob({ x: 0, y: 0 });
    onMove(0, 0);
  };

  return createElement(
    'div',
    {
      'data-testid': id,
      role: 'application',
      'aria-label': label,
      onPointerDown: (event: PointerEvent<HTMLDivElement>) => {
        if (holding.current !== null) return;
        event.preventDefault();
        holding.current = event.pointerId;
        event.currentTarget.setPointerCapture?.(event.pointerId);
        read(event);
      },
      onPointerMove: (event: PointerEvent<HTMLDivElement>) => {
        if (holding.current === event.pointerId) read(event);
      },
      onPointerUp: letGo,
      onPointerCancel: letGo,
      onLostPointerCapture: letGo,
      onContextMenu: (event: { preventDefault: () => void }) => event.preventDefault(),
      style: {
        ...untouchable,
        width: SIZE,
        height: SIZE,
        borderRadius: SIZE / 2,
        background: 'rgba(18,20,27,0.55)',
        border: `1px solid ${Colors.line}`,
        position: 'relative',
        boxSizing: 'border-box',
      },
    },
    createElement('div', {
      style: {
        position: 'absolute',
        left: SIZE / 2 - KNOB / 2 + knob.x,
        top: SIZE / 2 - KNOB / 2 + knob.y,
        width: KNOB,
        height: KNOB,
        borderRadius: KNOB / 2,
        background: knob.x || knob.y ? Colors.accent : 'rgba(238,234,224,0.35)',
        pointerEvents: 'none',
      },
    }),
  );
}

export function Hold({ id, label, lit, onDown, onUp }: HoldProps) {
  const holding = useRef<number | null>(null);
  const [down, setDown] = useState(false);
  const letGo = (event: PointerEvent<HTMLDivElement>) => {
    if (holding.current !== event.pointerId) return;
    holding.current = null;
    setDown(false);
    onUp();
  };
  const on = lit || down;
  return createElement(
    'div',
    {
      'data-testid': id,
      role: 'button',
      'aria-label': label,
      'aria-pressed': on,
      onPointerDown: (event: PointerEvent<HTMLDivElement>) => {
        if (holding.current !== null) return;
        event.preventDefault();
        holding.current = event.pointerId;
        event.currentTarget.setPointerCapture?.(event.pointerId);
        setDown(true);
        onDown();
      },
      onPointerUp: letGo,
      onPointerCancel: letGo,
      onLostPointerCapture: letGo,
      onContextMenu: (event: { preventDefault: () => void }) => event.preventDefault(),
      style: {
        ...untouchable,
        minHeight: 44,
        minWidth: 44,
        padding: '0 14px',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        borderRadius: 12,
        boxSizing: 'border-box',
        font: '600 15px system-ui, -apple-system, sans-serif',
        color: on ? Colors.onAccent : Colors.text,
        background: on ? Colors.accent : 'rgba(18,20,27,0.72)',
        border: `1px solid ${Colors.line}`,
      },
    },
    label,
  );
}
