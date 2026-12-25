/**
 * One reply from the game, drawn. A scene is its dice, its words and what stands under
 * them; a card or a notice is its words; a picture is a picture. Choices are buttons.
 */

import { Linking, Pressable, Text, useWindowDimensions, View } from 'react-native';

import { Arch } from '@/components/arch';
import { Icon, type IconName, isIcon } from '@/components/icon';
import { Lantern } from '@/components/lantern';
import { Clip, Picture, Voice } from '@/components/media';
import { MetRows } from '@/components/people';
import { RollBar } from '@/components/roll-bar';
import { Body, Button, Card, Muted, Told } from '@/components/ui';
import { Fonts, MaxContentWidth, Spacing } from '@/constants/theme';
import type { Choice, Look, Reply } from '@/lib/api';
import { makeStyles, useColours } from '@/lib/look';
import { set } from '@/lib/prose';

type Props = {
  reply: Reply;
  /** Where a picture's relative address is made whole. */
  absolute?: (url: string) => string;
  /** The player's sign-in, for a picture the game keeps for them alone. */
  token?: string;
  /** Given when this reply's choices can still be taken. */
  onChoose?: (choice: Choice) => void;
  busy?: boolean;
  /** The story's own picture and colours, which it opens under and ends under. */
  art?: string;
  look?: Look | null;
  /**
   * Given for the scene the story opens on, and for no other: the picture the game sent
   * after it, where one has come, and nothing where none has. The opening stands under
   * that picture, or under the story's own.
   */
  opening?: string;
  /**
   * Given for a scene in the middle of a story that stands under a picture of its own:
   * the picture's address, or nothing in it while the picture is still being made. The
   * arch is there from the start either way, so the words under it do not move when the
   * picture comes.
   */
  picture?: string;
  /** The faces of those the story has met, by the name it knows each by. */
  faces?: Record<string, string>;
};

export function isStory(reply: Reply): boolean {
  return reply.kind === 'scene' || reply.kind === 'ending';
}

/**
 * What a player should know of a choice before tapping it, under its words: the chance
 * that it works and what it risks. Nothing for a choice that is not rolled for: it
 * simply works.
 */
export function choiceOdds(choice: Choice): string {
  const parts: string[] = [];
  if (choice.chance != null) parts.push(`${choice.chance}%`);
  if (choice.risk) parts.push(`risks ${choice.risk}`);
  return parts.join(' · ');
}

/** What the game's own buttons are, drawn: by what each one does. */
const BY_KEY: readonly (readonly [RegExp, IconName])[] = [
  [/^(continue|arc)$/, 'go'],
  [/^(new|saves)$/, 'shelf'],
  [/^start:/, 'story'],
  [/^build$/, 'pen'],
  [/^(surprise|retry:)/, 'roll'],
  [/^sv:i:/, 'read'],
  [/^(sv:w:|wk:go:|wk:act$|open$)/, 'story'],
  [/^(sv:d:|delete)/, 'trouble'],
  [/^cast/, 'hero'],
];

/** The emoji a chat leads a line with. A bullet or a small square is not one. */
const LEAD = /^(?![\u25AA-\u25FE\u2022])[\p{Extended_Pictographic}\uFE0F\u200D]+\s*/u;
/** The lock a chat hangs on a story that is kept closed. */
const LOCK = /\s*\u{1F512}\uFE0F?\s*$/u;

/**
 * A line of the game's without the emoji a chat leads it with: in the app the same thing
 * is said by a drawn icon beside it, or by how the line is set.
 */
export function unmarked(line: string): string {
  return line.replace(LEAD, '').replace(LOCK, ' (closed)');
}

type Block = { head: boolean; words: string };

/** A heading is a few words. A whole sentence that leads with an emoji is still a sentence. */
const HEAD_AT_MOST = 48;

/**
 * A card's words, in the order the game wrote them. In a chat a heading is a short line
 * that leads with an emoji; here it is set as a heading, the first one as the card's
 * title, and the emoji is left to the chat.
 */
export function cardBlocks(text: string): Block[] {
  const blocks: Block[] = [];
  for (const line of text.split('\n')) {
    const words = unmarked(line);
    const head = LEAD.test(line) && words.length <= HEAD_AT_MOST;
    const last = blocks[blocks.length - 1];
    if (!head && last && !last.head) last.words += '\n' + words;
    else blocks.push({ head, words });
  }
  return blocks
    .map((block) => ({ head: block.head, words: block.words.replace(/^\n+|\s+$/g, '') }))
    .filter((block) => block.words);
}

function CardWords({ text }: { text: string }) {
  const styles = useStyles();
  return (
    <>
      {cardBlocks(text).map((block, index) =>
        block.head ? (
          <Text
            key={index}
            accessibilityRole="header"
            style={index === 0 ? styles.cardTitle : styles.cardHead}>
            {block.words}
          </Text>
        ) : (
          <Body key={index}>{block.words}</Body>
        ),
      )}
    </>
  );
}

/**
 * The drawn icon a choice carries: its kind, where the game says what kind of thing the
 * hero would be doing, or what one of the game's own buttons does. None where neither is
 * known: the words stand by themselves. The emoji the game sends with a choice is a
 * chat's, and is never shown here.
 */
export function choiceIcon(choice: Choice): IconName | null {
  if (choice.kind && isIcon(choice.kind)) return choice.kind;
  const found = BY_KEY.find(([pattern]) => pattern.test(choice.key));
  return found ? found[1] : null;
}

type RowProps = { choice: Choice; disabled?: boolean; onPress: () => void };

/**
 * One thing the hero might do: what kind of thing it is, its words, and at the right the
 * chance that it works with what it risks under it.
 */
function ChoiceRow({ choice, disabled, onPress }: RowProps) {
  const styles = useStyles();
  const colours = useColours();
  const odds = choiceOdds(choice);
  const icon = choiceIcon(choice);
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={odds ? `${choice.label} · ${odds}` : choice.label}
      testID={`choice-${choice.key}`}
      disabled={disabled}
      onPress={onPress}
      style={({ pressed }) => [styles.choice, (pressed || disabled) && styles.pressed]}>
      {icon ? <Icon name={icon} size={20} colour={colours.muted} /> : null}
      <Text style={styles.choiceLabel}>{choice.label}</Text>
      {odds ? (
        <View style={styles.odds}>
          {choice.chance != null ? <Text style={styles.chance}>{choice.chance}%</Text> : null}
          {choice.risk ? <Text style={styles.risk}>risks {choice.risk}</Text> : null}
        </View>
      ) : null}
    </Pressable>
  );
}

/** How the wide arch a story opens and ends under stands for its width: a low one, the width of the page. */
const WIDE_RISE = 0.58;
/** A scene in the middle of a story stands under a lower one: the picture leads, and the words are near. */
export const SCENE_RISE = 0.45;

/** A row of small arches, one for each ending the story has: the ones found are lit. */
function Pips({ found, of }: { found: number; of: number }) {
  const styles = useStyles();
  return (
    <View style={styles.pips} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      {Array.from({ length: Math.min(of, 8) }, (_, index) => (
        <View key={index} testID={index < found ? 'pip-found' : 'pip-left'} style={[styles.pip, index < found && styles.pipFound]} />
      ))}
    </View>
  );
}

const STEPS_INSIDE = /^(sv:w:|wk:go:)/;
const CHRONICLE = /^sv:i:/;
const RATING = /^rate:/;

/**
 * What stands under an ending, as it was drawn: going on with the story is the one
 * lamplight button, stepping inside and the chronicle sit side by side, and telling
 * another story is a quiet line under them. How it went for the player is one row of
 * small buttons, as it is in a chat. Anything else the game offers keeps its row.
 */
function EndingChoices({ choices, busy, onChoose }: { choices: Choice[]; busy?: boolean; onChoose: (choice: Choice) => void }) {
  const styles = useStyles();
  const colours = useColours();
  const take = (choice: Choice) => (choice.url ? void Linking.openURL(choice.url) : onChoose(choice));
  const on = choices.find((choice) => choice.key === 'continue' || choice.key === 'arc');
  const pair = choices.filter((choice) => STEPS_INSIDE.test(choice.key) || CHRONICLE.test(choice.key));
  const rating = choices.filter((choice) => RATING.test(choice.key));
  const another = choices.find((choice) => choice.key === 'new');
  const rest = choices.filter(
    (choice) => choice !== on && choice !== another && !pair.includes(choice) && !rating.includes(choice),
  );
  return (
    <View style={styles.choices}>
      {on ? <Button kind="accent" label={on.label} disabled={busy} onPress={() => take(on)} testID={`choice-${on.key}`} /> : null}
      {pair.length ? (
        <View style={styles.pair}>
          {pair.map((choice) => (
            <Pressable
              key={choice.key}
              accessibilityRole="button"
              accessibilityLabel={choice.label}
              testID={`choice-${choice.key}`}
              disabled={busy}
              onPress={() => take(choice)}
              style={({ pressed }) => [styles.choice, styles.half, (pressed || busy) && styles.pressed]}>
              <Icon name={CHRONICLE.test(choice.key) ? 'read' : 'story'} size={20} colour={colours.muted} />
              <Text style={styles.choiceLabel}>{choice.label}</Text>
            </Pressable>
          ))}
        </View>
      ) : null}
      {rest.map((choice) => (
        <ChoiceRow key={choice.key + choice.label} choice={choice} disabled={busy} onPress={() => take(choice)} />
      ))}
      {rating.length ? (
        <View style={styles.pair} testID="ending-ratings">
          {rating.map((choice) => (
            <Pressable
              key={choice.key}
              accessibilityRole="button"
              accessibilityLabel={choice.label}
              testID={`choice-${choice.key}`}
              disabled={busy}
              onPress={() => take(choice)}
              style={({ pressed }) => [styles.choice, styles.small, (pressed || busy) && styles.pressed]}>
              <Text style={styles.smallLabel}>{choice.label}</Text>
            </Pressable>
          ))}
        </View>
      ) : null}
      {another ? (
        <Pressable
          accessibilityRole="button"
          testID={`choice-${another.key}`}
          disabled={busy}
          onPress={() => take(another)}
          style={({ pressed }) => [styles.another, (pressed || busy) && styles.pressed]}>
          <Text style={styles.anotherWords}>{another.label}</Text>
        </Pressable>
      ) : null}
    </View>
  );
}

export function ReplyView({
  reply,
  absolute = (url) => url,
  token = '',
  onChoose,
  busy,
  art = '',
  look,
  faces = {},
  opening,
  picture,
}: Props) {
  const styles = useStyles();
  const colours = useColours();
  const { width } = useWindowDimensions();
  if (reply.kind === 'none') return null;
  if (reply.kind === 'media') {
    const uri = absolute(reply.url);
    return (
      <Card>
        {reply.media === 'photo' ? (
          <Picture uri={uri} token={token} label={unmarked(reply.text) || 'A picture of the scene'} />
        ) : reply.media === 'voice' ? (
          <Voice uri={uri} />
        ) : (
          <Clip uri={uri} />
        )}
        {reply.text ? <Body>{unmarked(reply.text)}</Body> : null}
      </Card>
    );
  }
  const story = isStory(reply);
  const ending = reply.kind === 'ending';
  const opens = reply.kind === 'scene' && opening !== undefined;
  // What it stands under: at an ending the story's own picture, at the opening the one
  // the game sent with it, which for a story from the shelf is the same picture.
  const over = ending ? art : opens ? opening || art : '';
  const column = Math.min(width, MaxContentWidth) - Spacing.three * 2; // the story's own column
  const inner = (
    <>
      {reply.kind === 'scene' && !opens && picture !== undefined ? (
        // A scene stands under its picture: the picture first, then how the dice fell,
        // then the telling. The arch is drawn before the picture is, holding the story's
        // own light, and the picture comes up in it: nothing under it moves.
        <Arch
          width={column}
          rise={SCENE_RISE}
          uri={picture ? absolute(picture) : ''}
          look={look}
          token={token}
          label={picture ? 'A picture of the scene' : undefined}
          rises
          testID="scene-arch"
        />
      ) : null}
      {reply.roll ? (
        <Card>
          <RollBar roll={reply.roll} />
        </Card>
      ) : reply.dice ? (
        <Muted style={styles.dice}>{unmarked(reply.dice)}</Muted>
      ) : null}
      {(ending || opens) && (over || look) ? (
        // A story opens and ends under its own picture, in the one shape: the doorway in,
        // and the same doorway out. With no picture the arch holds the story's own light.
        <Arch
          width={column}
          rise={WIDE_RISE}
          uri={over ? absolute(over) : ''}
          look={look}
          token={token}
          // A story a player described opens before its picture is drawn.
          rises={opens}
          testID={ending ? 'ending-arch' : 'opening-arch'}
        />
      ) : null}
      {(ending || opens) && reply.title ? (
        // Under the arch, a name: the story's as it opens, the ending's as it closes.
        <Text style={styles.heading} accessibilityRole="header">
          {reply.title}
        </Text>
      ) : null}
      {opens && reply.premise ? (
        // A story built for its player says first what one from the shelf has said on its
        // card: who they are, where, and what has brought them here.
        <Body style={styles.premise} testID="premise">
          {reply.premise}
        </Body>
      ) : null}
      {reply.kind === 'scene' && reply.place ? (
        // Where the story has come to, over the scene that is there: said when it
        // moves, and not again while it stays.
        <Text style={styles.place} testID="place">
          {reply.place}
        </Text>
      ) : null}
      {story ? (
        // A scene is what the Game Master tells: the book face, on the page itself, in
        // its paragraphs, with whoever it introduces a little heavier where first named.
        <View style={styles.prose} testID="prose">
          {set(reply.text, reply.named).map((paragraph, index) => (
            <Told key={index} testID="paragraph">
              {paragraph.map((piece, at) =>
                piece.name ? (
                  <Text key={at} style={styles.named} testID="named">
                    {piece.words}
                  </Text>
                ) : (
                  piece.words
                ),
              )}
            </Told>
          ))}
        </View>
      ) : reply.kind === 'sheet' ? (
        <Body style={styles.sheet}>{reply.text}</Body>
      ) : (
        <CardWords text={reply.text} />
      )}
      {story ? (
        // Whoever this scene introduced: from now on they are on the table's page.
        <MetRows
          met={(reply.met ?? []).map((met) => ({ ...met, face: faces[met.name] ?? '' }))}
          absolute={absolute}
          token={token}
          look={look}
        />
      ) : null}
      {reply.hero ? (
        <View style={styles.goalRow}>
          <Icon name="hero" size={18} colour={colours.muted} />
          <Muted style={styles.heroLine}>{unmarked(reply.hero)}</Muted>
        </View>
      ) : null}
      {reply.goal ? (
        <View style={styles.goalRow}>
          <Icon name="goal" size={18} colour={colours.accent} />
          <Text style={styles.goal}>{unmarked(reply.goal)}</Text>
        </View>
      ) : null}
      {ending && reply.endings ? (
        <View style={styles.count} testID="endings-count">
          <Pips found={reply.endings.found} of={reply.endings.of} />
          <Muted style={styles.countWords}>{[reply.endings.words, reply.stats].filter(Boolean).join(' · ')}</Muted>
        </View>
      ) : ending && reply.stats ? (
        <Muted>{reply.stats}</Muted>
      ) : null}
      {reply.round ? <Muted>{reply.round.split('\n').map(unmarked).join('\n')}</Muted> : null}
      {reply.hint && !(ending && reply.endings) ? (
        // An aside is the Game Master speaking beside the story: its lantern, and its voice.
        // Under an ending whose count is drawn it would only say that count again, in the
        // words a chat needs, so the row of arches stands in its place.
        <View style={styles.aside}>
          <Lantern size={26} tile={null} />
          <Text style={styles.asideWords}>{reply.hint}</Text>
        </View>
      ) : null}
      {onChoose && reply.choices.length > 0 && ending ? (
        <EndingChoices choices={reply.choices} busy={busy} onChoose={onChoose} />
      ) : onChoose && reply.choices.length > 0 ? (
        <View style={styles.choices}>
          {reply.choices.map((choice) => (
            <ChoiceRow
              key={choice.key + choice.label}
              choice={choice}
              disabled={busy}
              onPress={() => (choice.url ? void Linking.openURL(choice.url) : onChoose(choice))}
            />
          ))}
        </View>
      ) : null}
    </>
  );
  return story ? <View style={styles.scene}>{inner}</View> : <Card>{inner}</Card>;
}

const useStyles = makeStyles((colours) => ({
  scene: { gap: Spacing.two + 4 },
  dice: { fontFamily: Fonts.bookItalic, fontSize: 15, lineHeight: 21 },
  // A place is a small heading in the app's own face: it is the app speaking, not the
  // story. It sits close on the scene it heads.
  place: {
    color: colours.muted,
    fontFamily: Fonts.sansBold,
    fontSize: 11.5,
    lineHeight: 16,
    letterSpacing: 1,
    textTransform: 'uppercase',
    marginBottom: -Spacing.two,
  },
  // Air between a scene's paragraphs: half a line, not a whole blank one.
  prose: { gap: Spacing.three - 3 },
  named: { fontFamily: Fonts.bookMedium },
  heading: { color: colours.text, fontFamily: Fonts.bookMedium, fontSize: 27, lineHeight: 32 },
  premise: { color: colours.muted, marginTop: -Spacing.two },
  goalRow: { flexDirection: 'row', alignItems: 'flex-start', gap: Spacing.two },
  heroLine: { flex: 1 },
  goal: { flex: 1, color: colours.accent, fontFamily: Fonts.sansBold, fontSize: 15, lineHeight: 20 },
  sheet: { fontFamily: Fonts.mono, fontSize: 14 },
  cardTitle: { color: colours.text, fontFamily: Fonts.bookMedium, fontSize: 21, lineHeight: 27 },
  cardHead: {
    color: colours.text,
    fontFamily: Fonts.sansBold,
    fontSize: 15,
    lineHeight: 21,
    marginTop: Spacing.one,
  },
  aside: { flexDirection: 'row', alignItems: 'flex-start', gap: Spacing.two },
  asideWords: {
    flex: 1,
    color: colours.muted,
    fontFamily: Fonts.bookItalic,
    fontSize: 15.5,
    lineHeight: 22,
    paddingTop: 2,
  },
  choices: { gap: Spacing.two, marginTop: Spacing.one },
  choice: {
    minHeight: 50, // a comfortable thing to hit with a thumb
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.two + 4,
    paddingVertical: Spacing.two - 1,
    paddingHorizontal: Spacing.three - 2,
    borderRadius: 14,
    borderWidth: 1,
    borderColor: colours.line,
    backgroundColor: colours.surface,
  },
  pressed: { opacity: 0.6 },
  count: { flexDirection: 'row', alignItems: 'center', gap: Spacing.two + 2 },
  countWords: { flex: 1 },
  pips: { flexDirection: 'row', gap: 4 },
  // A small arch: an ending. Outlined until it is found.
  pip: {
    width: 14,
    height: 17,
    borderTopLeftRadius: 7,
    borderTopRightRadius: 7,
    borderWidth: 1.2,
    borderColor: colours.line,
  },
  pipFound: { backgroundColor: colours.accent, borderColor: colours.accent },
  pair: { flexDirection: 'row', gap: Spacing.two },
  half: { flex: 1 },
  // One of three in a row: how the story went for the player.
  small: { flex: 1, minHeight: 44, justifyContent: 'center', paddingHorizontal: Spacing.two },
  smallLabel: {
    color: colours.text,
    fontFamily: Fonts.sans,
    fontSize: 14,
    lineHeight: 19,
    textAlign: 'center',
    flexShrink: 1,
  },
  another: { alignSelf: 'center', paddingVertical: Spacing.two + 2, paddingHorizontal: Spacing.three },
  anotherWords: {
    color: colours.text,
    fontFamily: Fonts.sans,
    fontSize: 15,
    lineHeight: 20,
    textDecorationLine: 'underline',
  },
  choiceLabel: { flex: 1, color: colours.text, fontFamily: Fonts.sansMedium, fontSize: 15.5, lineHeight: 21 },
  odds: { alignItems: 'flex-end', gap: 1 },
  chance: { color: colours.accent, fontFamily: Fonts.sansBold, fontSize: 15, lineHeight: 20 },
  risk: { color: colours.muted, fontFamily: Fonts.sans, fontSize: 11.5, lineHeight: 15 },
}));
