/**
 * One reply from the game, drawn. A scene is its dice, its words and what stands under
 * them; a card or a notice is its words; a picture is a picture. Choices are buttons.
 */

import { Linking, Pressable, Text, View } from 'react-native';

import { Icon, type IconName, isIcon } from '@/components/icon';
import { Lantern } from '@/components/lantern';
import { Clip, Picture, Voice } from '@/components/media';
import { RollBar } from '@/components/roll-bar';
import { Body, Card, Epigraph, Muted, Told } from '@/components/ui';
import { Fonts, Spacing } from '@/constants/theme';
import type { Choice, Reply } from '@/lib/api';
import { makeStyles, useColours } from '@/lib/look';

type Props = {
  reply: Reply;
  /** Where a picture's relative address is made whole. */
  absolute?: (url: string) => string;
  /** The player's sign-in, for a picture the game keeps for them alone. */
  token?: string;
  /** Given when this reply's choices can still be taken. */
  onChoose?: (choice: Choice) => void;
  busy?: boolean;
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
  [/^(sv:w:|wk:go:|open$)/, 'story'],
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

export function ReplyView({ reply, absolute = (url) => url, token = '', onChoose, busy }: Props) {
  const styles = useStyles();
  const colours = useColours();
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
  const inner = (
    <>
      {reply.roll ? (
        <Card>
          <RollBar roll={reply.roll} />
        </Card>
      ) : reply.dice ? (
        <Muted style={styles.dice}>{unmarked(reply.dice)}</Muted>
      ) : null}
      {reply.kind === 'ending' && reply.title ? (
        <Text style={styles.heading} accessibilityRole="header">
          {reply.title}
        </Text>
      ) : null}
      {reply.epigraph ? <Epigraph>{reply.epigraph}</Epigraph> : null}
      {story ? (
        // A scene is what the Game Master tells: the book face, on the page itself.
        <Told>{reply.text}</Told>
      ) : reply.kind === 'sheet' ? (
        <Body style={styles.sheet}>{reply.text}</Body>
      ) : (
        <CardWords text={reply.text} />
      )}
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
      {reply.kind === 'ending' && reply.stats ? <Muted>{reply.stats}</Muted> : null}
      {reply.round ? <Muted>{reply.round.split('\n').map(unmarked).join('\n')}</Muted> : null}
      {reply.hint ? (
        // An aside is the Game Master speaking beside the story: its lantern, and its voice.
        <View style={styles.aside}>
          <Lantern size={26} tile={null} />
          <Text style={styles.asideWords}>{reply.hint}</Text>
        </View>
      ) : null}
      {onChoose && reply.choices.length > 0 ? (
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
  heading: { color: colours.text, fontFamily: Fonts.bookMedium, fontSize: 27, lineHeight: 32 },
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
  choiceLabel: { flex: 1, color: colours.text, fontFamily: Fonts.sansMedium, fontSize: 15.5, lineHeight: 21 },
  odds: { alignItems: 'flex-end', gap: 1 },
  chance: { color: colours.accent, fontFamily: Fonts.sansBold, fontSize: 15, lineHeight: 20 },
  risk: { color: colours.muted, fontFamily: Fonts.sans, fontSize: 11.5, lineHeight: 15 },
}));
