import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react-native';
import { AccessibilityInfo, Animated, StyleSheet } from 'react-native';

import {
  OWED_FOR, firstSaid, hang, isOpening, liveFrom, newestScene, openingOf, owedItsPicture, prompting, standing,
  standsUnder, takesOver,
} from '@/app/story';
import { Arch, RISE_MS } from '@/components/arch';
import { ReplyView, SCENE_RISE, cardBlocks, choiceIcon, choiceOdds, unmarked } from '@/components/reply-view';
import { zones } from '@/components/roll-bar';
import type { Reply, Roll, Turn } from '@/lib/api';
import { AFTER_A_MOVE, WATCH, follower } from '@/lib/later';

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

test('a reply that asks nothing back leaves the scene’s buttons where they were', () => {
  // In a chat a scene's buttons stay on its own message whatever is said after it. Here
  // they used to go as soon as the game confirmed a setting or showed the rolls, and the
  // only way on was to type.
  const scene = turn(1, { text: 'Rain.', say: '...or tell me what you\u2019d rather do.', choices: [climb] });
  for (const said of [
    turn(2, { kind: 'notice', text: 'Pictures: more.' }),
    turn(2, { kind: 'sheet', text: 'HP 9 of 9' }),
    turn(2, { kind: 'card', text: 'Every roll so far' }),
  ]) {
    expect(liveFrom([scene, said])).toBe(0);
    expect(liveFrom([scene, said, turn(3, { kind: 'media', media: 'photo', url: '/p.jpg', of: 1 })])).toBe(0);
    // The box to type in still says what the scene said.
    expect(prompting([scene, said])).toBe('...or tell me what you\u2019d rather do.');
  }
  // Something that offers choices of its own, or asks for something to be typed, takes the scene's place.
  expect(liveFrom([scene, turn(2, { kind: 'card', text: 'Begin again?', choices: [climb] })])).toBe(1);
  expect(liveFrom([scene, turn(2, { kind: 'notice', text: 'Tell me about the world you want.', placeholder: 'A sentence or two' })])).toBe(1);
  expect(liveFrom([scene, turn(2, { kind: 'notice', text: 'Say it your way.', ask: true })])).toBe(1);
  // So does the next turn of the story, whether or not it offers anything.
  expect(liveFrom([scene, turn(2, { text: 'The stair.' })])).toBe(1);
  expect(liveFrom([scene, turn(2, { kind: 'ending', title: 'The light returns' })])).toBe(1);
  // What is said beside the story never does, even with buttons of its own.
  expect(takesOver(reply({ kind: 'card', aside: true, text: 'A card to pass on', choices: [climb] }))).toBe(false);
  expect(takesOver(reply({ kind: 'none' }))).toBe(false);
});

test('the box to type in keeps the hint of the scene being answered when a picture arrives after it', () => {
  const scene = turn(1, { text: 'Rain.', say: '...or tell me what you\u2019d rather do.', choices: [climb] });
  const picture = turn(2, { kind: 'media', media: 'photo', url: '/v1/art/x/opening.jpg' });
  expect(prompting([scene])).toBe('...or tell me what you\u2019d rather do.');
  expect(prompting([scene, picture])).toBe('...or tell me what you\u2019d rather do.');
  // What the game asks for outright comes before a scene's own hint.
  expect(prompting([scene, turn(3, { kind: 'notice', text: 'What should the maker know?', placeholder: 'One thing' })])).toBe('One thing');
  // Where a turn has both, what is asked for outright is what the box says.
  expect(prompting([turn(5, { text: 'Rain.', say: 'a hint', placeholder: 'asked outright' })])).toBe('asked outright');
  // Nothing to say: the screen has words of its own for that.
  expect(prompting([turn(4, { kind: 'ending' })])).toBe('');
  expect(prompting([])).toBe('');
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
  expect(choiceIcon({ ...again, key: 'wk:act' })).toBe('story'); // and the one under a story's last decision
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
  // A scene in the middle of a story is never given an arch, whatever picture its story has.
  await render(<ReplyView reply={reply({ text: 'Rain.' })} art="/v1/art/silent-bell/opening.jpg" />);
  expect(screen.queryByTestId('ending-arch')).toBeNull();
  expect(screen.queryByTestId('opening-arch')).toBeNull();
});

const lamp = {
  ground: '#0F1B2B', surface: '#182842', line: '#2A3F60', text: '#EAF0F6', muted: '#9FB0C4',
  accent: '#F2C879', on_accent: '#1A1508', light: false,
};

test('a story opens under its own picture and its name, as it ends under them', async () => {
  // The board drew a scene under its picture. As first built, a story from the shelf opened
  // on a page of words: its picture came a moment later, as a card below the choices.
  const opening = reply({
    text: 'Snowmelt drips from the eaves.', title: 'The Silent Bell', goal: '🎯 Goal: ring the bell',
    hero: '🎭 You are Ilse Brandt.', choices: [climb],
  });
  const view = await render(
    <ReplyView
      reply={opening}
      opening=""
      art="/v1/art/silent-bell/opening.jpg"
      absolute={(url) => `http://game${url}`}
      onChoose={() => undefined}
    />,
  );
  expect(screen.getByTestId('opening-arch-picture').props.source).toEqual({ uri: 'http://game/v1/art/silent-bell/opening.jpg' });
  // The same wide, low arch an ending stands under: the way in and the way out are one shape.
  const frame = StyleSheet.flatten(screen.getByTestId('opening-arch').props.style) as { width: number; height: number };
  expect(frame.width).toBeGreaterThan(280);
  expect(frame.height).toBe(Math.round(frame.width * 0.58));
  expect(screen.getByRole('header', { name: 'The Silent Bell' })).toBeTruthy();
  expect(screen.queryByTestId('ending-arch')).toBeNull();
  // It is still the scene it was: its words, who is played, the goal and the choices.
  expect(screen.getByText('Snowmelt drips from the eaves.')).toBeTruthy();
  expect(screen.getByText('You are Ilse Brandt.')).toBeTruthy();
  expect(screen.getByTestId('choice-1')).toBeTruthy();

  // A story from the shelf has said what it is on its card. One built for its player says
  // it here, under its name and before its first scene.
  expect(screen.queryByTestId('premise')).toBeNull();
  const built = { ...opening, premise: 'You are the bell-ringer. The bell has not rung for three days.' };
  await view.rerender(<ReplyView reply={built} opening="/v1/media/title.jpg" absolute={(url) => `http://game${url}`} />);
  expect(screen.getByTestId('premise')).toHaveTextContent('You are the bell-ringer. The bell has not rung for three days.');
  // And only as the story opens: the same words on a later scene are not shown again.
  await view.rerender(<ReplyView reply={built} absolute={(url) => `http://game${url}`} />);
  expect(screen.queryByTestId('premise')).toBeNull();

  // The picture the game sent with the opening is the one it stands under: a story someone
  // described has no picture on the shelf, and is drawn one as it begins.
  await view.rerender(
    <ReplyView reply={opening} opening="/v1/media/title.jpg" art="" absolute={(url) => `http://game${url}`} />,
  );
  expect(screen.getByTestId('opening-arch-picture').props.source).toEqual({ uri: 'http://game/v1/media/title.jpg' });

  // One the game keeps for this player alone is asked for as that player.
  await view.rerender(
    <ReplyView reply={opening} opening="/v1/kept/c_1/title.jpg" token="secret" absolute={(url) => `http://game${url}`} />,
  );
  expect(screen.getByTestId('opening-arch-picture').props.source).toEqual({
    uri: 'http://game/v1/kept/c_1/title.jpg', headers: { Authorization: 'Bearer secret' },
  });

  // Until one has come, the arch holds the story's own light, and nothing moves when it does.
  await view.rerender(<ReplyView reply={opening} opening="" look={lamp} />);
  // On the page itself the waiting arch is a shade off the page: its shape is there to see.
  expect(screen.getByTestId('opening-arch')).toHaveStyle({ backgroundColor: lamp.surface });
  expect(screen.queryByTestId('opening-arch-picture')).toBeNull();

  // With neither a picture nor colours there is nothing to stand under: the name, then the words.
  await view.rerender(<ReplyView reply={opening} opening="" />);
  expect(screen.queryByTestId('opening-arch')).toBeNull();
  expect(screen.getByRole('header', { name: 'The Silent Bell' })).toBeTruthy();

  // An opening the screen was not told is the story's own (an older story further up the
  // page) is drawn as any scene is.
  await view.rerender(<ReplyView reply={opening} art="/v1/art/silent-bell/opening.jpg" look={lamp} />);
  expect(screen.queryByTestId('opening-arch')).toBeNull();
  expect(screen.queryByRole('header', { name: 'The Silent Bell' })).toBeNull();
});

test('the picture a story opens on is found once, over its opening, and is no other scene’s', () => {
  const turns = [
    turn(1, { kind: 'card', text: 'the shelf' }),
    turn(2, { text: 'Rain.', goal: '🎯 Goal: relight the lamp', title: 'The Drowned Light' }),
    turn(3, { kind: 'media', media: 'voice', url: '/v1/media/opening.ogg' }),
    turn(4, { kind: 'card', aside: true, text: 'How to play' }),
    turn(5, { kind: 'media', media: 'photo', url: '/v1/art/drowned-light/opening.jpg' }),
    turn(6, { text: 'The stair.' }),
    turn(7, { kind: 'media', media: 'photo', url: '/v1/media/stair.jpg' }),
  ];
  // The first picture after the opening, whatever else was said between: it is drawn over
  // the opening, and the screen leaves its own place in the story empty.
  expect(openingOf(turns)).toEqual({ scene: 1, picture: 4, url: '/v1/art/drowned-light/opening.jpg' });
  // Until it has come the opening has none of its own.
  expect(openingOf(turns.slice(0, 4))).toEqual({ scene: 1, picture: -1, url: '' });
  // A picture that comes once the story has moved on is that scene's, and stays where it is.
  expect(openingOf([turns[1], turns[5], turns[6]])).toEqual({ scene: 0, picture: -1, url: '' });
  // The story at the table now is the newest that opens among the turns the screen holds.
  const another = [...turns, turn(8, { kind: 'ending' }), turn(9, { text: 'Snow.', goal: '🎯 Goal: ring the bell' })];
  expect(openingOf(another)).toEqual({ scene: 8, picture: -1, url: '' });
  // A story joined part-way, its opening further back than the screen holds, has none here.
  expect(openingOf([turns[5], turns[6]])).toBeNull();
  expect(openingOf([])).toBeNull();
  // A scene opens a story when it says the goal. A card that quotes one does not.
  expect(isOpening(reply({ goal: '🎯 Goal: relight the lamp' }))).toBe(true);
  expect(isOpening(reply({ text: 'Rain.' }))).toBe(false);
  expect(isOpening(reply({ kind: 'card', goal: '🎯 Goal: relight the lamp' }))).toBe(false);
  expect(isOpening(undefined)).toBe(false);
});

test('the screen looks again as it opens only for a story just begun that is still owed its picture', () => {
  const opening = turn(1, { text: 'The ice sings underfoot.', goal: '🎯 Goal: find the lamp-seller' });
  const drawn = turn(2, { kind: 'media', media: 'photo', url: '/v1/kept/c_9/title.jpg' });
  // A story someone described has no picture on the shelf: one is drawn as it begins.
  expect(owedItsPicture([opening], '')).toBe(true);
  expect(owedItsPicture([turn(0, { kind: 'card', text: 'the shelf' }), opening], '')).toBe(true);
  // Once it has come there is nothing to look for.
  expect(owedItsPicture([opening, drawn], '')).toBe(false);
  // A story from the shelf has its picture from the first moment.
  expect(owedItsPicture([opening], '/v1/art/silent-bell/opening.jpg')).toBe(false);
  // A story that has moved on is past its opening: what comes now comes after a move.
  expect(owedItsPicture([opening, turn(3, { text: 'The stalls are shuttered.' })], '')).toBe(false);
  // And a screen that holds no opening has none to wait for.
  expect(owedItsPicture([turn(5, { text: 'Mid-story.' })], '')).toBe(false);
  expect(owedItsPicture([], '')).toBe(false);
});

test('after a move the reader is shown what the game answered from its top, and on opening the newest scene', () => {
  // The page used to go to its foot whenever anything was added: an ending was entered at
  // the card under it, and a scene longer than the screen at its buttons.
  const ended = [
    turn(20, { kind: 'ending', title: 'The bell rings at dawn' }),
    turn(21, { kind: 'card', aside: true, text: '🎴 A card to pass on' }),
    turn(22, { kind: 'media', media: 'photo', url: '/v1/kept/ending.jpg' }),
  ];
  expect(firstSaid(ended)).toBe(20); // the ending, and not the card that came with it
  expect(firstSaid([turn(5, { kind: 'media', media: 'photo', url: '/p.jpg' }), turn(6, { text: 'Next.' })])).toBe(6);
  expect(firstSaid([turn(7, { kind: 'sheet', text: 'HP 9 of 9' })])).toBe(7); // something the player asked to see
  // A picture by itself moves nobody: whoever is reading is left where they are.
  expect(firstSaid([turn(8, { kind: 'media', media: 'photo', url: '/p.jpg' })])).toBeUndefined();
  expect(firstSaid([turn(9, { kind: 'none' })])).toBeUndefined();
  expect(firstSaid([])).toBeUndefined();
  // Opening the screen, the reader begins at the newest scene, with whatever came after it below.
  expect(newestScene(ended)).toBe(20);
  expect(newestScene([turn(1, {}), turn(2, { kind: 'card' }), turn(3, {}), turn(4, { kind: 'media', media: 'photo' })])).toBe(3);
  expect(newestScene([turn(1, { kind: 'card' })])).toBeUndefined();
  expect(newestScene([])).toBeUndefined();
});

test('an ending of a story with colours and no picture stands under an arch of those colours', async () => {
  await render(<ReplyView reply={reply({ kind: 'ending', title: 'THE END', text: 'It ends.' })} look={lamp} />);
  expect(screen.getByTestId('ending-arch')).toHaveStyle({ backgroundColor: '#0F1B2B' });
  expect(screen.queryByTestId('ending-arch-picture')).toBeNull();
});

const rolled = (over: Partial<Roll>): Roll => ({
  stat: 'Wits', chance: 75, rolled: 16, rolled_text: '16', needed: 9, works_from: 6, works: true,
  verdict: 'it works, cleanly',
  ...over,
});

test('a scene is set in paragraphs, under the place it has come to, with a new name a little heavier', async () => {
  // From the private test: a scene was a wall of text, and a reader had to work out who
  // people were. The game says where the story has come to and whose names are new.
  const text =
    'The lamp room is a ring of cold glass. Aldous Brine, the keeper of the light, stands at the gear.\n\n"It was never the oil," he says.';
  const view = await render(
    <ReplyView reply={reply({ kind: 'scene', text, place: 'The lamp room', named: ['Aldous Brine'] })} />,
  );
  expect(screen.getByTestId('place').props.children).toBe('The lamp room');
  // A small heading in the app's own face: it is the app that says where, not the story.
  expect(screen.getByTestId('place')).toHaveStyle({ textTransform: 'uppercase', fontFamily: 'InstrumentSans_600SemiBold' });
  expect(screen.getAllByTestId('paragraph')).toHaveLength(2);
  expect(screen.getByTestId('prose')).toHaveStyle({ gap: 13 }); // air between them, less than a blank line
  const named = screen.getAllByTestId('named');
  expect(named).toHaveLength(1);
  expect(named[0].props.children).toBe('Aldous Brine');
  expect(named[0]).toHaveStyle({ fontFamily: 'Newsreader_500Medium' });
  expect(screen.getByText(/^The lamp room is a ring of cold glass\. Aldous Brine, the keeper/)).toBeTruthy(); // still one run of words
  const drawn = JSON.stringify(screen.toJSON());
  expect(drawn.indexOf('"testID":"place"')).toBeLessThan(drawn.indexOf('"testID":"prose"'));

  // An ending says no place. A scene of an older game says none, and is one paragraph as sent.
  await view.rerender(<ReplyView reply={reply({ kind: 'ending', text, place: 'The lamp room' })} />);
  expect(screen.queryByTestId('place')).toBeNull();
  expect(screen.getAllByTestId('paragraph')).toHaveLength(2);
  await view.rerender(<ReplyView reply={reply({ kind: 'scene', text: 'One block.' })} />);
  expect(screen.queryByTestId('place')).toBeNull();
  expect(screen.getAllByTestId('paragraph')).toHaveLength(1);
  expect(screen.queryByTestId('named')).toBeNull();
});

test('a roll is drawn as one number against one threshold', async () => {
  // Twenty faces: those under the lowest that works, the near misses, and the clean ones.
  const faces = zones({ needed: 9, works_from: 6 });
  expect(faces).toHaveLength(20);
  expect(faces.slice(0, 5)).toEqual(['fails', 'fails', 'fails', 'fails', 'fails']);
  expect(faces.slice(5, 8)).toEqual(['close', 'close', 'close']);
  expect(faces.slice(8).every((zone) => zone === 'clean')).toBe(true);
  expect(zones({ needed: 20, works_from: 20 }).filter((zone) => zone !== 'fails')).toEqual(['clean']);

  const line = '🎲 Search the keeper’s desk: needed 9, rolled 16. It works, cleanly.';
  const view = await render(
    <ReplyView reply={reply({ text: 'The hook is bare.', dice: line, roll: rolled({ what: 'Search the keeper’s desk' }) })} />,
  );
  // Over the bar, what was tried: the words of the choice, not the name of a strength.
  expect(screen.getByTestId('roll-what').props.children).toBe('Search the keeper’s desk');
  expect(screen.queryByText(/% chance/)).toBeNull();
  expect(screen.getByTestId('icon-roll')).toBeTruthy(); // the app's own drawn die
  // Under it, the order a chat's line says them in: needed, rolled, and what came of it.
  expect(screen.getByText('Needed 9 · rolled 16')).toBeTruthy();
  expect(screen.getByTestId('roll-verdict').props.children).toBe('It works, cleanly');
  expect(screen.getByTestId('roll-landed-clean')).toBeTruthy();
  expect(screen.getByLabelText('Needed 9, rolled 16')).toBeTruthy(); // one sentence, not twenty cells
  expect(screen.queryByText(line)).toBeNull(); // not said twice
  // The numbers keep their line, and a long verdict is what gives way to them.
  expect(screen.getByText('Needed 9 · rolled 16')).toHaveStyle({ flexShrink: 0 });
  expect(screen.getByTestId('roll-verdict')).toHaveStyle({ flexShrink: 1, textAlign: 'right' });
  const order = JSON.stringify(screen.toJSON());
  expect(order.indexOf('roll-what')).toBeLessThan(order.indexOf('roll-landed-clean'));
  expect(order.indexOf('roll-landed-clean')).toBeLessThan(order.indexOf('roll-verdict'));

  await view.rerender(
    <ReplyView reply={reply({ text: 'x', roll: rolled({ rolled: 7, rolled_text: '7', verdict: 'close: it works, at a cost' }) })} />,
  );
  expect(screen.getByTestId('roll-landed-close')).toBeTruthy();
  expect(screen.getByText('Close: it works, at a cost')).toBeTruthy();
  // A game that does not yet say what was tried names what it rolled for, as it did.
  expect(screen.getByTestId('roll-what').props.children).toBe('Wits · 75% chance');

  const failed = rolled({ rolled: 3, rolled_text: '3 (the worse of 3 and 12)', works: false, verdict: 'it fails' });
  await view.rerender(<ReplyView reply={reply({ text: 'x', roll: failed })} />);
  expect(screen.getByTestId('roll-landed-fails')).toBeTruthy();
  expect(screen.getByText('Needed 9 · rolled 3 (the worse of 3 and 12)')).toBeTruthy();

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

// The three that follow are about when a look is made, to the millisecond, so they are run
// on a clock that is moved by hand: a real one is late whenever the machine is busy.

test('while a picture is owed the screen looks closely for it, and goes back to its usual looks once it has come', async () => {
  // What the real picture service was seen to take, on 16 December 2026, was 2.2 to 9.5
  // seconds: the first close look comes just after the quickest, and the rest keep within
  // two and a half seconds of whenever it does come.
  expect(WATCH).toEqual({ first: 3000, every: 2500, for: 30000 });
  jest.useFakeTimers();
  try {
    const at: number[] = [];
    const began = Date.now();
    let owed = true;
    const following = follower(
      async () => {
        at.push(Date.now() - began);
        if (at.length === 3) owed = false; // the third look brings the picture
      },
      AFTER_A_MOVE,
      () => owed,
    );
    following.start();
    await jest.advanceTimersByTimeAsync(2999);
    expect(at).toEqual([]); // not at the first of the usual looks, a second and a half in
    await jest.advanceTimersByTimeAsync(1);
    expect(at).toEqual([3000]);
    await jest.advanceTimersByTimeAsync(5000);
    expect(at).toEqual([3000, 5500, 8000]);
    // The picture has come. What follows is the usual looks, from their first: the close
    // looks used none of them up, and none comes after the picture.
    await jest.advanceTimersByTimeAsync(200_000);
    expect(at).toEqual([3000, 5500, 8000, 9500, 14_000, 23_000, 38_000, 68_000, 108_000]);
  } finally {
    jest.useRealTimers();
  }
});

test('a picture that never comes is looked closely for only so long, and then the usual looks run out', async () => {
  jest.useFakeTimers();
  try {
    const at: number[] = [];
    const began = Date.now();
    const following = follower(
      async () => {
        at.push(Date.now() - began);
      },
      AFTER_A_MOVE,
      () => true, // owed for ever
    );
    following.start();
    await jest.advanceTimersByTimeAsync(31_000);
    // Every two and a half seconds from the third, until half a minute has gone.
    const close = [3000, 5500, 8000, 10_500, 13_000, 15_500, 18_000, 20_500, 23_000, 25_500, 28_000, 30_500];
    expect(at).toEqual(close);
    // Then the usual six, and nothing after them.
    await jest.advanceTimersByTimeAsync(600_000);
    expect(at).toEqual([...close, 32_000, 36_500, 45_500, 60_500, 90_500, 130_500]);
  } finally {
    jest.useRealTimers();
  }
});

test('with nothing owed the looks are the usual ones and no others', async () => {
  jest.useFakeTimers();
  try {
    const at: number[] = [];
    const began = Date.now();
    const following = follower(
      async () => {
        at.push(Date.now() - began);
      },
      AFTER_A_MOVE,
      () => false,
    );
    following.start();
    await jest.advanceTimersByTimeAsync(600_000);
    expect(at).toEqual([1500, 6000, 15_000, 30_000, 60_000, 100_000]);
    // A follower that is told nothing of watching looks the same way.
    at.length = 0;
    const plain = follower(async () => {
      at.push(Date.now() - began);
    });
    const from = Date.now() - began;
    plain.start();
    await jest.advanceTimersByTimeAsync(600_000);
    expect(at.map((when) => when - from)).toEqual([1500, 6000, 15_000, 30_000, 60_000, 100_000]);
  } finally {
    jest.useRealTimers();
  }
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
  // Her face, from the game's own address made whole, a little larger than its arch and
  // hung from the arch's top, where her head is: the arch is 46 wide and 54 tall, so the
  // square it is cut from is 54 x 1.19 across, centred, and a sliver of it is above.
  const face = within(rows[0]).getByTestId('met-face-picture', { includeHiddenElements: true });
  expect(face.props.source).toEqual({ uri: 'http://game/v1/face/drowned-light/0123456789abcdef0123456789abcdef.jpg' });
  const side = 54 * 1.19;
  expect(face).toHaveStyle({ position: 'absolute', width: side, height: side, left: (46 - side) / 2, top: -side * 0.02 });
  expect(face.props.style).not.toEqual(expect.arrayContaining([expect.objectContaining({ transform: expect.anything() })]));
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

// -- a scene under its picture, its place kept from the start ---------------------------------------

const photo = (seq: number, url: string, of?: number, text = '') => turn(seq, { kind: 'media', media: 'photo', url, of, text });

test('a picture stands over the scene the game says it is of, and is no card of its own', () => {
  const turns = [
    turn(1, { text: 'Rain.', goal: '🎯 Goal: relight the lamp', pictured: true }),
    photo(2, '/v1/kept/c_1/title.jpg', 1),
    turn(3, { text: 'The stair.', pictured: true }),
    turn(4, { kind: 'card', aside: true, text: 'How to play' }),
    photo(5, 'https://files.example/stair.jpg', 3),
    turn(6, { text: 'The gallery.' }),
    turn(7, { text: 'The lamp room.', pictured: true }),
  ];
  const hung = hang(turns);
  expect([...hung.over]).toEqual([[1, '/v1/kept/c_1/title.jpg'], [3, 'https://files.example/stair.jpg']]);
  expect([...hung.taken]).toEqual([1, 4]); // where the two pictures are in the list: drawn over, not again below
  // The picture a story opens on is found the same way.
  expect(openingOf(turns)).toEqual({ scene: 0, picture: 1, url: '/v1/kept/c_1/title.jpg' });
  // What each scene stands under. A scene whose picture has come stands under it for good.
  expect(standsUnder(turns[2], hung, 7)).toBe('https://files.example/stair.jpg');
  // The newest scene, its picture still being made: the place is kept, with nothing in it yet.
  expect(standsUnder(turns[6], hung, 7)).toBe('');
  // A scene the game is making no picture for has no arch.
  expect(standsUnder(turns[5], hung, 7)).toBeUndefined();
  // Nor has anything that is not a scene.
  expect(standsUnder(turns[3], hung, 7)).toBeUndefined();
  expect(standsUnder(turn(9, { kind: 'ending', pictured: true }), hung, 9)).toBeUndefined();
});

test('a place kept for a picture is given up once the story has moved on, and a picture that comes then is not shown', () => {
  const left = turn(3, { text: 'The stair.', pictured: true });
  const newer = turn(4, { text: 'The lamp room.' });
  // While it is the newest scene its place is kept.
  expect(standsUnder(left, hang([left]), 3)).toBe('');
  // The page has turned: no arch stands empty over a scene already read.
  expect(standsUnder(left, hang([left, newer]), 4)).toBeUndefined();
  // The game shows a picture only while its scene is the one on screen. Should one slip
  // through after, it is neither set over the scene it is of (the words being read would
  // move) nor left under the scene after it (it would pass for that scene's).
  const late = [left, newer, photo(5, 'https://files.example/stair.jpg', 3)];
  const hung = hang(late);
  expect(hung.over.size).toBe(0);
  expect([...hung.taken]).toEqual([2]);
  expect(standsUnder(left, hung, 4)).toBeUndefined();
  expect(standsUnder(newer, hung, 4)).toBeUndefined();
  // The same with the opening: one that came after the story moved on is not the opening's.
  const opened = [turn(1, { text: 'Rain.', goal: '🎯 Goal: relight the lamp', pictured: true }), newer, photo(5, '/v1/kept/c_1/title.jpg', 1)];
  expect(openingOf(opened)).toEqual({ scene: 0, picture: -1, url: '' });
  expect([...hang(opened).taken]).toEqual([2]);
});

test('an ending’s picture stays a card, and so does one whose scene is further back than the page goes', () => {
  // An ending stands under the story’s own picture: the one drawn of the ending follows it.
  const ended = [turn(8, { kind: 'ending', title: 'The light returns', pictured: true }), photo(9, '/v1/kept/c_1/ending.jpg', 8)];
  expect(hang(ended).over.size).toBe(0);
  expect(hang(ended).taken.size).toBe(0);
  // The screen opened part-way: the picture is on the page and its scene is not.
  const joined = [photo(12, 'https://files.example/a.jpg', 11), turn(13, { text: 'Next.' })];
  expect(hang(joined).over.size).toBe(0);
  expect(hang(joined).taken.size).toBe(0);
  // One scene, one picture: anything more of the same scene is left as it came.
  const twice = [turn(3, { text: 'The stair.', pictured: true }), photo(4, 'https://files.example/a.jpg', 3), photo(5, 'https://files.example/b.jpg', 3)];
  expect([...hang(twice).over]).toEqual([[3, 'https://files.example/a.jpg']]);
  expect([...hang(twice).taken]).toEqual([1]);
});

test('a picture from an older game names no scene: only the one a story opens on is placed, by where it comes', () => {
  const opening = turn(1, { text: 'Rain.', goal: '🎯 Goal: relight the lamp' });
  const turns = [opening, photo(2, '/v1/art/drowned-light/opening.jpg'), turn(3, { text: 'The stair.' }), photo(4, 'https://files.example/stair.jpg')];
  const hung = hang(turns);
  expect([...hung.over]).toEqual([[1, '/v1/art/drowned-light/opening.jpg']]);
  expect([...hung.taken]).toEqual([1]); // the scene's own stays a card under it, as it always was
  expect(standsUnder(turns[2], hung, 3)).toBeUndefined();
  // A chapter of a chronicle that arrives as a new story opens has its words under it: it
  // is a card, and is not taken for that story's picture.
  const chapter = photo(2, '/v1/kept/c_0/chapter-1.jpg', undefined, 'Chapter one. The lamp had been dark a week.');
  expect(hang([opening, chapter]).over.size).toBe(0);
  expect(hang([opening, chapter, photo(3, '/v1/art/drowned-light/opening.jpg')]).over.get(1)).toBe('/v1/art/drowned-light/opening.jpg');
  // An opening that says its own picture is coming waits for that one.
  const promised = turn(1, { text: 'Rain.', goal: '🎯 Goal: relight the lamp', pictured: true });
  const stray = [promised, photo(2, '/v1/kept/c_0/loose.jpg'), photo(3, '/v1/kept/c_1/title.jpg', 1)];
  expect([...hang(stray).over]).toEqual([[1, '/v1/kept/c_1/title.jpg']]);
  expect([...hang(stray).taken]).toEqual([2]);
});

test('the screen looks again for the newest scene’s picture when the game says one is being made', () => {
  const scene = turn(5, { text: 'The stair.', pictured: true });
  // In the middle of a story the picture on the shelf is the story’s, not this scene’s.
  expect(owedItsPicture([scene], '/v1/art/silent-bell/opening.jpg')).toBe(true);
  expect(owedItsPicture([scene, turn(6, { kind: 'sheet', text: 'HP 9 of 9' })], '')).toBe(true); // something asked for meanwhile
  // It has come; or none was promised; or the story has moved on to a scene owed none.
  expect(owedItsPicture([scene, photo(6, 'https://files.example/stair.jpg', 5)], '')).toBe(false);
  expect(owedItsPicture([turn(5, { text: 'The stair.' })], '')).toBe(false);
  expect(owedItsPicture([scene, turn(6, { text: 'The lamp room.' })], '')).toBe(false);
  // An ending stands under the story’s own picture: there is nothing to keep a place for.
  expect(owedItsPicture([scene, turn(6, { kind: 'ending', pictured: true })], '')).toBe(false);
});

test('a picture long overdue by the game’s own clock is not looked for, and one from a game that tells no time is', () => {
  const told = (at: number, over: Partial<Reply> = {}) => [{ ...turn(5, { text: 'The stair.', pictured: true, ...over }), at }];
  const now = 1_800_000_000;
  expect(owedItsPicture(told(now - 4), '', undefined, now)).toBe(true); // told four seconds ago: its picture is on its way
  expect(owedItsPicture(told(now - OWED_FOR), '', undefined, now)).toBe(true);
  expect(owedItsPicture(told(now - OWED_FOR - 1), '', undefined, now)).toBe(false); // it is not coming now
  // The game gives the picture service three quarters of a minute, so this is twice that.
  expect(OWED_FOR).toBe(90);
  // The same for a story that has just begun and has no picture on the shelf.
  const opened = (at: number) => told(at, { goal: '🎯 Goal: relight the lamp', pictured: false });
  expect(owedItsPicture(opened(now - 4), '', undefined, now)).toBe(true);
  expect(owedItsPicture(opened(now - 3600), '', undefined, now)).toBe(false);
  // An older game says nothing of the time, and a turn may say nothing of when: looked for, as before.
  // The device's own clock is never asked: it may be wrong, and this scene is years old by any clock.
  expect(owedItsPicture(told(1_000_000_000), '')).toBe(true);
  expect(owedItsPicture([turn(5, { text: 'The stair.', pictured: true })], '', undefined, now)).toBe(true);
});

test('a scene in the middle of a story stands under an arch that is there before its picture', async () => {
  const told = reply({ text: 'The stair goes up.', roll: rolled({}), pictured: true, choices: [climb] });
  const view = await render(
    <ReplyView reply={told} picture="" look={lamp} absolute={(url) => `http://game${url}`} onChoose={() => undefined} />,
  );
  // The place is kept: an arch in the story's own colours, with no picture in it yet.
  const kept = screen.getByTestId('scene-arch');
  const size = { width: StyleSheet.flatten(kept.props.style).width, height: StyleSheet.flatten(kept.props.style).height };
  expect(size.height).toBe(Math.round(size.width * SCENE_RISE));
  expect(kept).toHaveStyle({ backgroundColor: lamp.surface }); // a shade off the page: its shape is there to see
  expect(screen.queryByTestId('scene-arch-picture')).toBeNull();
  expect(screen.queryByLabelText('A picture of the scene')).toBeNull(); // nothing to say of it yet

  // The picture comes into the arch already there: the arch is the size it was.
  await view.rerender(
    <ReplyView reply={told} picture="/v1/media/stair.jpg" look={lamp} absolute={(url) => `http://game${url}`} onChoose={() => undefined} />,
  );
  expect(screen.getByTestId('scene-arch-picture').props.source).toEqual({ uri: 'http://game/v1/media/stair.jpg' });
  expect(screen.getByTestId('scene-arch')).toHaveStyle(size);
  expect(screen.getByLabelText('A picture of the scene')).toBeTruthy();
  expect(screen.queryByTestId('picture')).toBeNull(); // and it is no card of its own

  // As the board drew it: the picture, then how the dice fell, then the telling.
  const drawn = JSON.stringify(screen.toJSON());
  const at = (mark: string) => drawn.indexOf(mark);
  expect(at('"testID":"scene-arch"')).toBeGreaterThan(-1);
  expect(at('"testID":"scene-arch"')).toBeLessThan(at('"testID":"roll-bar"'));
  expect(at('"testID":"roll-bar"')).toBeLessThan(at('The stair goes up.'));

  // No picture and no place kept: the scene is its dice and its words, as before.
  await view.rerender(<ReplyView reply={told} look={lamp} onChoose={() => undefined} />);
  expect(screen.queryByTestId('scene-arch')).toBeNull();
  // An ending is not given a scene's arch, whatever it is handed.
  await view.rerender(<ReplyView reply={reply({ kind: 'ending', text: 'The lamp burns.' })} picture="/v1/media/stair.jpg" />);
  expect(screen.queryByTestId('scene-arch')).toBeNull();
});

test('the scene a story opens on stands under one arch, whatever it is handed', async () => {
  const opening = reply({ text: 'Rain.', title: 'The Drowned Light', goal: '🎯 Goal: relight the lamp', pictured: true });
  await render(<ReplyView reply={opening} opening="" picture="" look={lamp} />);
  expect(screen.getAllByTestId('opening-arch')).toHaveLength(1);
  expect(screen.queryByTestId('scene-arch')).toBeNull();
});

test('a scene stands under a lower arch than the one a story opens under', async () => {
  // The board drew a scene's picture from 132 to 200 high on a page 358 wide: the picture
  // leads, and the words are near. The arch a story opens and ends under is the tall one.
  expect(SCENE_RISE).toBe(0.45);
  const high = (testID: string) => StyleSheet.flatten(screen.getByTestId(testID).props.style).height as number;
  const view = await render(<ReplyView reply={reply({ text: 'The stair.', pictured: true })} picture="" look={lamp} />);
  const scene = high('scene-arch');
  await view.rerender(
    <ReplyView reply={reply({ text: 'Rain.', title: 'The Drowned Light', goal: '🎯 Goal: relight the lamp' })} opening="" look={lamp} />,
  );
  expect(scene).toBeLessThan(high('opening-arch'));
  expect(scene / high('opening-arch')).toBeCloseTo(0.45 / 0.58, 1);
});

test('a kept place needs no colours of the story’s to be kept', async () => {
  // An older story has none. The arch is still there before the picture, in the quiet look.
  await render(<ReplyView reply={reply({ text: 'The stair goes up.', pictured: true })} picture="" />);
  expect(screen.getByTestId('scene-arch')).toBeTruthy();
});

test('a picture comes up in the arch that waited for it, and is simply there for someone who asked for less movement', async () => {
  const less = jest.spyOn(AccessibilityInfo, 'isReduceMotionEnabled');
  const timing = jest.spyOn(Animated, 'timing');
  try {
    less.mockResolvedValue(false);
    const view = await render(<Arch width={300} rise={SCENE_RISE} uri="http://game/a.jpg" look={lamp} rises testID="scene-arch" />);
    // Until it has loaded, the picture is not seen: the arch still holds the story's light.
    expect(screen.getByTestId('scene-arch-picture')).toHaveStyle({ opacity: 0 });
    expect(timing).not.toHaveBeenCalled();
    await fireEvent(screen.getByTestId('scene-arch-picture'), 'load');
    // Loaded: it is brought up, over half a second. (The phone itself moves it; under the
    // test runner there is no phone, so what is checked is what it was asked to do.)
    expect(timing).toHaveBeenCalledTimes(1);
    expect(timing.mock.calls[0][1]).toMatchObject({ toValue: 1, duration: RISE_MS });
    expect(RISE_MS).toBeGreaterThanOrEqual(300);
    expect(RISE_MS).toBeLessThanOrEqual(800);
    await view.unmount();

    // Asked for less movement: no rising. It is there as soon as it has loaded.
    timing.mockClear();
    less.mockResolvedValue(true);
    await render(<Arch width={300} rise={SCENE_RISE} uri="http://game/b.jpg" look={lamp} rises testID="scene-arch" />);
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0)); // the phone has answered what it was asked
    });
    expect(screen.getByTestId('scene-arch-picture')).toHaveStyle({ opacity: 0 });
    await fireEvent(screen.getByTestId('scene-arch-picture'), 'load');
    expect(screen.getByTestId('scene-arch-picture')).toHaveStyle({ opacity: 1 });
    expect(timing).not.toHaveBeenCalled();
  } finally {
    less.mockRestore();
    timing.mockRestore();
  }
});

test('an arch that does not wait for its picture draws it as it always did', async () => {
  await render(<Arch width={120} uri="http://game/a.jpg" look={lamp} testID="shelf-arch" />);
  const picture = screen.getByTestId('shelf-arch-picture');
  expect(StyleSheet.flatten(picture.props.style).opacity).toBeUndefined();
  await waitFor(() => expect(picture.props.source).toEqual({ uri: 'http://game/a.jpg' }));
});
