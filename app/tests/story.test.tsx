import { fireEvent, render, screen } from '@testing-library/react-native';

import { liveFrom, standing } from '@/app/story';
import { ReplyView } from '@/components/reply-view';
import type { Reply, Turn } from '@/lib/api';

function reply(over: Partial<Reply>): Reply {
  return {
    kind: 'scene', text: '', dice: '', status: '', hint: '', say: '', pin: '', title: '', goal: '',
    hero: '', stats: '', round: '', aside: false, toast: '', ask: false, placeholder: '', media: '',
    url: '', open: '', choices: [],
    ...over,
  };
}

function turn(seq: number, over: Partial<Reply>): Turn {
  return { id: '', seq, status: 'done', reply: reply(over) };
}

const climb = { key: '1', label: 'Climb to the lamp room', emoji: '🪜', url: '', data: 'c1:4:1' };

test('the goal and where the story stands come from what the game last said of them', () => {
  const turns = [
    turn(1, { kind: 'card', text: 'the shelf' }),
    turn(2, { status: 'Chapter 1 of 3 · 0 of 2 lamp faults', pin: '🎯 Relight the lamp\nAt stake: forty souls' }),
    turn(3, { kind: 'notice', aside: true, text: 'How to play', status: 'not a scene' }),
    turn(4, { status: 'Chapter 1 of 3 · 1 of 2 lamp faults' }),
  ];
  expect(standing(turns, { goal: 'fallback', status: '' })).toEqual({
    goal: 'Relight the lamp',
    status: 'Chapter 1 of 3 · 1 of 2 lamp faults',
  });
  expect(standing([], { goal: 'from home', status: 'as home said' })).toEqual({
    goal: 'from home',
    status: 'as home said',
  });
  // An ending has no "where it stands": the goal remains, the status goes.
  expect(standing([...turns, turn(5, { kind: 'ending' })], { goal: '', status: '' }).status).toBe('');
});

test('choices can be taken from the last turn that is not an aside, and from what follows it', () => {
  const turns = [
    turn(1, { choices: [climb] }),
    turn(2, { kind: 'ending', choices: [climb] }),
    turn(3, { kind: 'card', aside: true, text: '🎴 A card to pass on' }),
    turn(4, { kind: 'media', media: 'photo', url: '/v1/art/x/opening.jpg', aside: true }),
  ];
  expect(liveFrom(turns)).toBe(1); // the ending's buttons still work under the card and the picture
  expect(liveFrom([turn(1, { choices: [climb] })])).toBe(0);
  expect(liveFrom([])).toBe(0);
});

test('a scene shows its dice, its words and its choices, and a tap is passed on', async () => {
  const chosen: string[] = [];
  await render(
    <ReplyView
      reply={reply({ text: 'Rain comes sideways.', dice: '🎲 d20(13)', choices: [climb], goal: '🎯 Goal: relight the lamp' })}
      onChoose={(choice) => chosen.push(choice.data)}
    />,
  );
  expect(screen.getByText('Rain comes sideways.')).toBeTruthy();
  expect(screen.getByText('🎲 d20(13)')).toBeTruthy();
  expect(screen.getByText('🎯 Goal: relight the lamp')).toBeTruthy();
  await fireEvent.press(screen.getByTestId('choice-1'));
  expect(chosen).toEqual(['c1:4:1']);
});

test('a scene that has passed shows its words and no buttons', async () => {
  await render(<ReplyView reply={reply({ text: 'An older scene.', choices: [climb] })} />);
  expect(screen.getByText('An older scene.')).toBeTruthy();
  expect(screen.queryByTestId('choice-1')).toBeNull();
});

test('a picture is drawn from the address the game gave, made whole', async () => {
  await render(
    <ReplyView
      reply={reply({ kind: 'media', media: 'photo', url: '/v1/art/x/opening.jpg', text: 'The lamp room' })}
      absolute={(url) => `http://game${url}`}
    />,
  );
  const picture = screen.getByLabelText('The lamp room');
  expect(picture.props.source).toEqual({ uri: 'http://game/v1/art/x/opening.jpg' });
});
