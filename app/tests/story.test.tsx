import { fireEvent, render, screen, within } from '@testing-library/react-native';
import { StyleSheet } from 'react-native';

import { liveFrom, standing } from '@/app/story';
import { ReplyView, cardBlocks, choiceIcon, choiceOdds, unmarked } from '@/components/reply-view';
import { zones } from '@/components/roll-bar';
import type { Reply, Roll, Turn } from '@/lib/api';
import { AFTER_A_MOVE, follower } from '@/lib/later';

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
  expect(screen.getByText('d20(13)')).toBeTruthy(); // an older game's line for the roll, without the chat's die
  // The goal carries the app's own drawn flag, in place of the emoji a chat shows.
  expect(screen.getByText('Goal: relight the lamp')).toBeTruthy();
  expect(screen.getByTestId('icon-goal')).toBeTruthy();
  expect(screen.queryByText(/🎯/)).toBeNull();
  await fireEvent.press(screen.getByTestId('choice-1'));
  expect(chosen).toEqual(['c1:4:1']);
});

test('a choice says the chance that it works and what it risks, before it is tapped', async () => {
  const risky = { ...climb, chance: 45, risk: 'harm' };
  const sure = { key: '2', label: 'Read the logbook', emoji: '📖', url: '', data: 'c1:4:2', chance: null, risk: '' };
  expect(choiceOdds(risky)).toBe('45% · risks harm');
  expect(choiceOdds({ ...risky, risk: '' })).toBe('45%');
  expect(choiceOdds(sure)).toBe(''); // it is not rolled for: nothing to say
  expect(choiceOdds(climb)).toBe(''); // an older game sends neither
  const chosen: string[] = [];
  await render(<ReplyView reply={reply({ text: 'Rain.', choices: [risky, sure] })} onChoose={(c) => chosen.push(c.data)} />);
  // The chance stands at the right of the words with the risk under it, so a long choice
  // never wraps mid-number...
  expect(screen.getByText('Climb to the lamp room')).toBeTruthy();
  expect(screen.getByText('45%')).toBeTruthy();
  expect(screen.getByText('risks harm')).toBeTruthy();
  // ...and one sentence for someone who is listening and not looking. No emoji is read out.
  expect(screen.getByLabelText('Climb to the lamp room · 45% · risks harm')).toBeTruthy();
  expect(screen.getByLabelText('Read the logbook')).toBeTruthy();
  await fireEvent.press(screen.getByTestId('choice-1'));
  expect(chosen).toEqual(['c1:4:1']);
});

test('a choice carries a drawn icon for its kind, and one of the game\u2019s own buttons for what it does', async () => {
  const kinded = { ...climb, key: '3', kind: 'climb' };
  const unknown = { ...climb, key: '2', kind: 'juggle', label: 'Juggle the lamps' };
  const again = { key: 'new', label: 'Tell another story', emoji: '📖', url: '', data: 'c1:0:new', chance: null, risk: '' };
  expect(choiceIcon(kinded)).toBe('climb');
  expect(choiceIcon(unknown)).toBeNull(); // a kind the app has no drawing for is not an error
  expect(choiceIcon(climb)).toBeNull(); // a story begun before choices had kinds says none
  expect(choiceIcon({ ...climb, kind: 'decide' })).toBe('decide'); // what a finale puts
  expect(choiceIcon({ ...climb, kind: 'refuse' })).toBe('refuse');
  expect(choiceIcon({ ...climb, kind: 'other' })).toBe('other'); // the plain mark
  expect(choiceIcon(again)).toBe('shelf');
  expect(choiceIcon({ ...again, key: 'sv:w:c_1' })).toBe('story'); // a scene to step into: the arch
  await render(<ReplyView reply={reply({ text: 'Rain.', choices: [kinded, climb, again] })} onChoose={() => undefined} />);
  expect(screen.getByTestId('icon-climb')).toBeTruthy();
  expect(screen.getByTestId('icon-shelf')).toBeTruthy();
  // A chat's emoji is a chat's. Where the game names no kind, the words stand alone.
  expect(screen.queryByText('🪜')).toBeNull();
  expect(screen.queryByText('📖')).toBeNull();
  expect(screen.getAllByText('Climb to the lamp room')).toHaveLength(2); // with a kind, and without
});

test('a card of the game\u2019s is set with headings where a chat leads a short line with an emoji', async () => {
  const text = [
    '🛂 Your passport', '', 'Endings found:', '  • The Drowned Light: 1 of 2', '',
    '🔨 Now', '  • Maps', '',
    '📋 The board: what is being worked on, and what players have asked for.',
    '1. The Glass Ledger · chapter 2 of 3 🔒',
  ].join('\n');
  expect(cardBlocks(text)).toEqual([
    { head: true, words: 'Your passport' },
    { head: false, words: 'Endings found:\n  • The Drowned Light: 1 of 2' },
    { head: true, words: 'Now' },
    // A whole sentence is not a heading, and a bullet is not an emoji.
    {
      head: false,
      words:
        '  • Maps\n\nThe board: what is being worked on, and what players have asked for.\n' +
        '1. The Glass Ledger · chapter 2 of 3 (closed)',
    },
  ]);
  expect(cardBlocks('Nothing here leads with anything.')).toEqual([
    { head: false, words: 'Nothing here leads with anything.' },
  ]);
  expect(unmarked('✉️ A note from the maker')).toBe('A note from the maker');
  expect(unmarked('• a bullet stays')).toBe('• a bullet stays');
  await render(<ReplyView reply={reply({ kind: 'card', text })} />);
  expect(screen.getByRole('header', { name: 'Your passport' })).toBeTruthy();
  expect(screen.getByRole('header', { name: 'Now' })).toBeTruthy();
  expect(screen.queryByText(/🛂|🔨|📋|🔒/u)).toBeNull();
  // A hero's sheet is columns: it is left exactly as the game set it.
  await render(<ReplyView reply={reply({ kind: 'sheet', text: '🎭 Mira Voss\nHP 10/10' })} />);
  expect(screen.getByText('🎭 Mira Voss\nHP 10/10')).toBeTruthy();
});

test('an ending stands under its story’s picture, counts the endings found, and lays its buttons as drawn', async () => {
  const chosen: string[] = [];
  const button = (key: string, label: string) => ({ key, label, emoji: '', url: '', data: `c1:0:${key}` });
  const choices = [
    button('new', 'Tell another story'),
    button('rate:3', 'Loved it'),
    button('rate:2', 'It was fine'),
    button('rate:1', 'Not for me'),
    button('sv:i:c_1', 'The chronicle'),
    button('sv:w:c_1', 'Step inside'),
    button('feedback', 'Tell the maker one thing'),
    button('continue', 'Continue this story'),
  ];
  await render(
    <ReplyView
      reply={reply({
        kind: 'ending', title: 'The bell rings at dawn', text: 'The clapper swings home.',
        stats: '17 turns · 10 of 14 rolls went your way', endings: { found: 1, of: 3, words: '1 of 3 endings' }, choices,
        hint: 'Well played. That is one of this story’s three endings.',
      })}
      art="/v1/art/silent-bell/opening.jpg"
      absolute={(url) => `http://game${url}`}
      onChoose={(choice) => chosen.push(choice.key)}
    />,
  );
  // The story's own picture, from the game's address, in the one shape.
  expect(screen.getByTestId('ending-arch-picture').props.source).toEqual({ uri: 'http://game/v1/art/silent-bell/opening.jpg' });
  // A wide arch and a low one, the width of the story's own column: not the passport's near-square.
  const frame = StyleSheet.flatten(screen.getByTestId('ending-arch').props.style) as { width: number; height: number };
  expect(frame.width).toBeGreaterThan(280);
  expect(frame.height).toBe(Math.round(frame.width * 0.58));
  expect(screen.getByRole('header', { name: 'The bell rings at dawn' })).toBeTruthy();
  // One small arch for each ending the story has: the one found is lit. They are a
  // picture of the count, which the words beside them say: a screen reader passes them over.
  expect(screen.queryAllByTestId('pip-found')).toHaveLength(0);
  expect(screen.getAllByTestId('pip-found', { includeHiddenElements: true })).toHaveLength(1);
  expect(screen.getAllByTestId('pip-left', { includeHiddenElements: true })).toHaveLength(2);
  expect(screen.getByText('1 of 3 endings · 17 turns · 10 of 14 rolls went your way')).toBeTruthy();
  // The count is said once. The line a chat needs, which says it in words, is not drawn under it.
  expect(screen.queryByText(/Well played/)).toBeNull();
  // Going on is the one lamplight button, whatever order the game sent them in.
  expect(screen.getByTestId('choice-continue')).toHaveStyle({ backgroundColor: '#F6DFA8' });
  expect(screen.getByTestId('choice-sv:w:c_1')).not.toHaveStyle({ backgroundColor: '#F6DFA8' });
  // How it went for the player is one row of three, as it is in a chat.
  const ratings = within(screen.getByTestId('ending-ratings'));
  expect(ratings.getAllByRole('button').map((each) => each.props.accessibilityLabel)).toEqual(['Loved it', 'It was fine', 'Not for me']);
  // Anything else the game offers keeps a row of its own.
  expect(screen.getByTestId('choice-feedback')).toBeTruthy();
  // Every one of them is still there to take, and takes what it took.
  const every = ['continue', 'sv:w:c_1', 'sv:i:c_1', 'feedback', 'rate:3', 'rate:2', 'rate:1', 'new'];
  for (const key of every) {
    await fireEvent.press(screen.getByTestId(`choice-${key}`));
  }
  expect(chosen).toEqual(every);
  // Stepping inside wears the arch, the chronicle the book.
  expect(screen.getByTestId('icon-story')).toBeTruthy();
  expect(screen.getByTestId('icon-read')).toBeTruthy();
});

test('an ending with nothing to count shows its numbers alone, and one with no picture or colours no arch', async () => {
  await render(
    <ReplyView
      reply={reply({
        kind: 'ending', title: 'THE END', text: 'It ends.', stats: '9 turns · 4 of 6 rolls went your way',
        hint: 'Well played. Another?',
      })}
    />,
  );
  expect(screen.getByText('9 turns · 4 of 6 rolls went your way')).toBeTruthy();
  expect(screen.queryByTestId('endings-count')).toBeNull();
  expect(screen.queryByTestId('ending-arch')).toBeNull();
  // With no count drawn, the Game Master's word under the ending is its own line, as ever.
  expect(screen.getByText('Well played. Another?')).toBeTruthy();
  // A scene is never given an arch, whatever picture its story has.
  await render(<ReplyView reply={reply({ text: 'Rain.' })} art="/v1/art/silent-bell/opening.jpg" />);
  expect(screen.queryByTestId('ending-arch')).toBeNull();
});

test('an ending of a story with colours and no picture stands under an arch of those colours', async () => {
  const bell = {
    ground: '#0F1B2B', surface: '#182842', line: '#2A3F60', text: '#EAF0F6', muted: '#9FB0C4',
    accent: '#F2C879', on_accent: '#1A1508', light: false,
  };
  await render(<ReplyView reply={reply({ kind: 'ending', title: 'THE END', text: 'It ends.' })} look={bell} />);
  expect(screen.getByTestId('ending-arch')).toHaveStyle({ backgroundColor: '#0F1B2B' });
  expect(screen.queryByTestId('ending-arch-picture')).toBeNull();
});

const rolled = (over: Partial<Roll>): Roll => ({
  stat: 'Wits', chance: 75, rolled: 16, rolled_text: '16', needed: 9, works_from: 6, works: true,
  verdict: 'it works, cleanly',
  ...over,
});

test('a roll is drawn as one number against one threshold', async () => {
  // Twenty faces: those under the lowest that works, the near misses, and the clean ones.
  const faces = zones({ needed: 9, works_from: 6 });
  expect(faces).toHaveLength(20);
  expect(faces.slice(0, 5)).toEqual(['fails', 'fails', 'fails', 'fails', 'fails']);
  expect(faces.slice(5, 8)).toEqual(['close', 'close', 'close']);
  expect(faces.slice(8).every((zone) => zone === 'clean')).toBe(true);
  expect(zones({ needed: 20, works_from: 20 }).filter((zone) => zone !== 'fails')).toEqual(['clean']);

  const view = await render(
    <ReplyView reply={reply({ text: 'The hook is bare.', dice: '🎲 Wits · 75% chance · rolled 16', roll: rolled({}) })} />,
  );
  expect(screen.getByText('Wits · 75% chance')).toBeTruthy();
  expect(screen.getByTestId('icon-roll')).toBeTruthy(); // the app's own drawn die
  expect(screen.getByText('it works, cleanly')).toBeTruthy();
  expect(screen.getByText('Rolled 16')).toBeTruthy();
  expect(screen.getByText('Needed 9')).toBeTruthy();
  expect(screen.getByTestId('roll-landed-clean')).toBeTruthy();
  expect(screen.getByLabelText('Rolled 16, needed 9')).toBeTruthy(); // one sentence, not twenty cells
  expect(screen.queryByText('🎲 Wits · 75% chance · rolled 16')).toBeNull(); // not said twice

  await view.rerender(
    <ReplyView reply={reply({ text: 'x', roll: rolled({ rolled: 7, rolled_text: '7', verdict: 'close: it works, at a cost' }) })} />,
  );
  expect(screen.getByTestId('roll-landed-close')).toBeTruthy();
  expect(screen.getByText('close: it works, at a cost')).toBeTruthy();

  const failed = rolled({ rolled: 3, rolled_text: '3 (the worse of 3 and 12)', works: false, verdict: 'it fails' });
  await view.rerender(<ReplyView reply={reply({ text: 'x', roll: failed })} />);
  expect(screen.getByTestId('roll-landed-fails')).toBeTruthy();
  expect(screen.getByText('Rolled 3 (the worse of 3 and 12)')).toBeTruthy();

  // A game that sends no numbers, or hides its dice, is shown its line, less the chat's die.
  await view.rerender(<ReplyView reply={reply({ text: 'x', dice: '🎲 the line as sent', roll: null })} />);
  expect(screen.getByText('the line as sent')).toBeTruthy();
  expect(screen.queryByTestId('roll-bar')).toBeNull();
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

const soon = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

test('after a move the screen looks again a few times, further apart, and then stops', async () => {
  // What the game says unasked can come a minute after it was asked for: "your scene is ready".
  expect(AFTER_A_MOVE.reduce((sum, gap) => sum + gap, 0)).toBeGreaterThanOrEqual(90_000);
  expect([...AFTER_A_MOVE].sort((a, b) => a - b)).toEqual(AFTER_A_MOVE);
  let looks = 0;
  const following = follower(async () => {
    looks += 1;
  }, [10, 20, 30]);
  following.start();
  expect(looks).toBe(0);
  await soon(150);
  expect(looks).toBe(3);
  await soon(80);
  expect(looks).toBe(3); // and then it stops by itself
});

test('a new move starts the looking again, and leaving the screen ends it', async () => {
  let looks = 0;
  const following = follower(async () => {
    looks += 1;
    if (looks === 2) throw new Error('no connection'); // a look that fails does not end the looking
  }, [20, 20, 20]);
  following.start();
  await soon(30);
  expect(looks).toBe(1);
  following.start(); // another move: the count begins again
  await soon(120);
  expect(looks).toBe(4);
  following.start();
  following.cancel(); // the screen is gone
  await soon(100);
  expect(looks).toBe(4);
});

test('a look that is still in the air when the screen goes starts nothing after it', async () => {
  let looks = 0;
  let finish = () => {};
  const following = follower(
    () =>
      new Promise<void>((resolve) => {
        looks += 1;
        finish = resolve;
      }),
    [10, 10, 10],
  );
  following.start();
  await soon(40);
  expect(looks).toBe(1); // asked, and not yet answered
  following.cancel();
  finish();
  await soon(60);
  expect(looks).toBe(1);
});

test('a scene that introduces someone says so under its words, with their face where there is one', async () => {
  const met = [{ name: 'Orla Venn', who: 'the keeper of the light' }, { name: 'Old Tam', who: 'a ferryman' }];
  await render(
    <ReplyView
      reply={reply({ text: 'A woman looks up from the lamp.', met })}
      absolute={(url) => `http://game${url}`}
      faces={{ 'Orla Venn': '/v1/face/drowned-light/0123456789abcdef0123456789abcdef.jpg' }}
    />,
  );
  const rows = screen.getAllByTestId('met');
  expect(rows).toHaveLength(2);
  // Several at once are said once, in one card, two abreast: a card each would push the
  // scene's choices off the screen.
  expect(screen.getAllByText('You have met')).toHaveLength(1);
  expect(within(screen.getByTestId('met-several')).getAllByTestId('met')).toHaveLength(2);
  expect(rows[0]).toHaveStyle({ width: '50%' });
  expect(within(rows[0]).getByText('Orla Venn')).toBeTruthy();
  // Her face, from the game's own address made whole, a little larger than its arch.
  const face = within(rows[0]).getByTestId('met-face-picture', { includeHiddenElements: true });
  expect(face.props.source).toEqual({ uri: 'http://game/v1/face/drowned-light/0123456789abcdef0123456789abcdef.jpg' });
  expect(face).toHaveStyle({ transform: [{ scale: 1.19 }] });
  // Someone with no face is still said to have been met, under the story's own light.
  expect(within(rows[1]).getByText('Old Tam')).toBeTruthy();
  expect(within(rows[1]).queryByTestId('met-face-picture', { includeHiddenElements: true })).toBeNull();
  // Read out as one thing: who was met, and who they are.
  expect(screen.getByLabelText('You have met Orla Venn, the keeper of the light')).toBeTruthy();
});

test('a scene that introduces one person says so in a line of their own, as drawn', async () => {
  await render(
    <ReplyView
      reply={reply({ text: 'A woman looks up from the lamp.', met: [{ name: 'Orla Venn', who: 'the keeper of the light' }] })}
      absolute={(url) => `http://game${url}`}
      faces={{ 'Orla Venn': '/v1/face/drowned-light/0123456789abcdef0123456789abcdef.jpg' }}
    />,
  );
  const row = screen.getByTestId('met');
  expect(screen.queryByTestId('met-several')).toBeNull();
  expect(within(row).getByText('You have met')).toBeTruthy();
  expect(within(row).getByText('Orla Venn')).toBeTruthy();
  expect(within(row).getByTestId('met-face-picture', { includeHiddenElements: true })).toBeTruthy();
  expect(screen.getByLabelText('You have met Orla Venn, the keeper of the light')).toBeTruthy();
});

test('a scene that introduces nobody, a game too old to say, and a card say nothing of the kind', async () => {
  const nothingSaid = () => {
    expect(screen.queryByTestId('met')).toBeNull();
    expect(screen.queryByText('You have met')).toBeNull(); // not even an empty card
  };
  await render(<ReplyView reply={reply({ text: 'Rain comes sideways.', met: [] })} />);
  nothingSaid();
  await screen.unmount();
  await render(<ReplyView reply={reply({ text: 'Rain comes sideways.' })} />);
  nothingSaid();
  await screen.unmount();
  await render(<ReplyView reply={reply({ kind: 'card', text: 'A card', met: [{ name: 'Orla Venn', who: 'x' }] })} />);
  nothingSaid();
});
