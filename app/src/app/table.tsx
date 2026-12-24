import { useEffect, useState } from 'react';
import { Text, useWindowDimensions, View } from 'react-native';

import { Arch } from '@/components/arch';
import { Icon } from '@/components/icon';
import { heroZoom, People } from '@/components/people';
import { StoryMap } from '@/components/story-map';
import { Body, Busy, Card, Muted, Screen, Title } from '@/components/ui';
import { Fonts, MaxContentWidth, Spacing } from '@/constants/theme';
import { ApiError, type TableView } from '@/lib/api';
import { makeStyles, useColours, useWear } from '@/lib/look';
import { useSession } from '@/lib/session';

function signed(value: number): string {
  return value >= 0 ? `+${value}` : `${value}`;
}

export default function TableScreen() {
  const styles = useStyles();
  const colours = useColours();
  const { api, table } = useSession();
  const [view, setView] = useState<TableView | null>(null);
  const [problem, setProblem] = useState('');
  // A story's table wears the story's colours. Until the table has been fetched nothing
  // is known, and whatever is being worn stays on: coming here from the story does not
  // flash the quiet look in between.
  useWear(view === null ? undefined : (view.story?.look ?? null));

  useEffect(() => {
    let live = true;
    api
      .table(table)
      .then((found) => live && setView(found))
      .catch((error: unknown) => {
        if (!live) return;
        if (table && error instanceof ApiError && error.status === 404) {
          // A group's table is shown to the players seated at it, and to nobody else.
          setProblem('This table is for the players seated at it. Take a seat in the group’s chat, then open this again.');
        } else {
          setProblem(error instanceof Error ? error.message : 'Something went wrong.');
        }
      });
    return () => {
      live = false;
    };
  }, [api, table]);

  if (!view) return <Screen>{problem ? <Body>{problem}</Body> : <Busy label="Unrolling the map" />}</Screen>;
  const story = view.story;
  if (!story) {
    return (
      <Screen>
        <Title>Table</Title>
        <Body>No story is open. When one is, its map, its quest log and your hero are here.</Body>
      </Screen>
    );
  }
  return (
    <Screen>
      <Title>{story.title}</Title>
      {story.place ? <Muted>{story.place}</Muted> : null}

      <Card>
        <Text style={styles.heading} accessibilityRole="header">Quest log</Text>
        <View style={styles.top}>
          <Icon name="goal" size={18} colour={colours.accent} />
          <Body style={styles.goal}>{story.goal}</Body>
        </View>
        {story.stakes ? <Muted>At stake: {story.stakes}</Muted> : null}
        {story.saga ? <Muted>The saga: {story.saga}</Muted> : null}
        <Body>
          Chapter {story.chapter.n} of {story.chapter.of}
          {story.chapter.title ? `: ${story.chapter.title}` : ''}
        </Body>
        {story.chapter.objectives.map((objective) => (
          <View key={objective.label} style={styles.place}>
            {objective.done >= objective.total ? (
              <Icon name="check" size={18} colour={colours.accent} label="Done" />
            ) : (
              <View style={styles.box} />
            )}
            <Body testID="objective" style={styles.fill}>
              {objective.label}
              {objective.total > 1 ? ` (${objective.done} of ${objective.total})` : ''}
            </Body>
          </View>
        ))}
        {story.clock ? (
          <View style={styles.place}>
            <Icon name="clock" size={16} colour={colours.muted} />
            <Muted>{clockWords(story.clock)}</Muted>
          </View>
        ) : null}
        {story.ended ? <Muted>This story has ended.</Muted> : null}
      </Card>

      <Places story={story} />

      {(view.heroes ?? []).map((hero) => (
        <Card key={hero.name}>
          <View style={styles.who}>
            {hero.face ? (
              // The hero's own face, in the one shape: drawn once, when the story was made.
              // A hero of the player's own has a face that is theirs alone: asked for as them.
              <Arch
                width={64} rise={0.9} face uri={api.absolute(hero.face)} token={api.token}
                zoom={heroZoom(hero.face)} label={hero.look} testID="hero-face"
              />
            ) : null}
            <View style={styles.fill}>
              <Text style={styles.heading} accessibilityRole="header">
                {hero.name}
                {hero.mine ? '' : ' (another player)'}
              </Text>
              {hero.concept ? <Muted>{hero.concept}</Muted> : null}
            </View>
          </View>
          <Body>
            HP {hero.hp} of {hero.hp_max}
            {hero.conditions.length ? ` · ${hero.conditions.join(', ')}` : ''}
          </Body>
          {hero.strengths?.length ? (
            // The five strengths, a line each, what comes most easily first, with what
            // each is in plain words. They stood in one row of names and numbers.
            <View testID="strengths" style={styles.strengths}>
              <Muted>{view.words?.strengths ?? 'What each strength adds to a roll:'}</Muted>
              {hero.strengths.map((each) => (
                <View key={each.stat} testID="strength" style={styles.strength}>
                  <Body style={styles.stat}>
                    {each.stat} {signed(each.value)}
                  </Body>
                  <Muted style={styles.fill}>{each.what}</Muted>
                </View>
              ))}
            </View>
          ) : (
            <Muted>
              {Object.entries(hero.stats)
                .map(([stat, value]) => `${stat[0].toUpperCase()}${stat.slice(1)} ${signed(value)}`)
                .join(' · ')}
            </Muted>
          )}
          <Body>{hero.inventory.length ? `Carries: ${hero.inventory.join(', ')}` : 'Carries nothing'}</Body>
        </Card>
      ))}

      <People
        people={view.people ?? []}
        absolute={(url) => api.absolute(url)}
        token={api.token}
        look={story.look}
      />

      {story.recap.length ? (
        <Card>
          <Text style={styles.heading} accessibilityRole="header">So far</Text>
          {story.recap.map((line, index) => (
            <Muted key={index}>{line}</Muted>
          ))}
        </Card>
      ) : null}
      {table ? (
        <Muted testID="group-note">
          This is your group’s table. It is played in the group’s chat, and your own stories are
          in your chat with the game.
        </Muted>
      ) : null}
    </Screen>
  );
}

/**
 * Where the story has been. Where the game drew a map of its places, that is the map:
 * dark, and lit wherever the story has come to. Where it drew none (or the picture
 * cannot be fetched) it is the places in the order they were reached, as it always was.
 * Either way the game says how many of the story's places have been found, when its
 * plan lists them.
 */
function Places({ story }: { story: NonNullable<TableView['story']> }) {
  const styles = useStyles();
  const { api } = useSession();
  const { width } = useWindowDimensions();
  // How wide the card's inside really is, once it has been laid out; until then it is
  // reckoned from the page's column.
  const [measured, setMeasured] = useState(0);
  const [gone, setGone] = useState(false);
  const map = story.map ?? null;
  const inside = measured || Math.min(width, MaxContentWidth) - Spacing.three * 4 - 4;
  return (
    <Card>
      <Text style={styles.heading} accessibilityRole="header">Map</Text>
      {map && map.art && !gone ? (
        <View testID="map-drawn" onLayout={(event) => setMeasured(Math.floor(event.nativeEvent.layout.width))}>
          <StoryMap
            map={map}
            uri={api.absolute(map.art)}
            token={api.token}
            inside={inside}
            onGone={() => setGone(true)}
          />
          {map.here ? (
            <View style={[styles.place, styles.under]}>
              <View style={[styles.dot, styles.dotHere]} />
              <Body style={styles.fill} testID="map-here-words">{map.here}</Body>
            </View>
          ) : null}
        </View>
      ) : (
        <>
          {story.places.length === 0 ? <Muted>Nowhere yet but where it begins.</Muted> : null}
          {story.places.map((place, index) => (
            <View key={place} style={styles.place}>
              <View style={[styles.dot, place === story.here && styles.dotHere]} />
              <Body style={place === story.here ? styles.here : undefined}>
                {index + 1}. {place}
              </Body>
            </View>
          ))}
        </>
      )}
      {map ? <Muted testID="map-count">{map.words}</Muted> : null}
    </Card>
  );
}

/**
 * The clock in words. The game says them, as it does under every scene; for a game too
 * old to, the app says them by the same rule: one hour, never "1 hours".
 */
export function clockWords(clock: { left: number; unit: string; until: string; words?: string }): string {
  if (clock.words) return clock.words;
  if (clock.left <= 0) return `no ${clock.unit} left until ${clock.until}`;
  const unit = clock.left === 1 && clock.unit.endsWith('s') ? clock.unit.slice(0, -1) : clock.unit;
  return `${clock.left} ${unit} until ${clock.until}`;
}

const useStyles = makeStyles((colours) => ({
  heading: { color: colours.text, fontFamily: Fonts.bookMedium, fontSize: 20, lineHeight: 25 },
  goal: { flex: 1, color: colours.accent, fontFamily: Fonts.sansBold },
  place: { flexDirection: 'row', gap: Spacing.two, alignItems: 'center' },
  top: { flexDirection: 'row', gap: Spacing.two, alignItems: 'flex-start' },
  who: { flexDirection: 'row', gap: Spacing.three - 4, alignItems: 'center' },
  fill: { flex: 1 },
  strengths: { gap: Spacing.half },
  strength: { flexDirection: 'row', alignItems: 'baseline', gap: Spacing.two },
  stat: { width: 112, fontFamily: Fonts.sansBold, fontSize: 15, lineHeight: 21 },
  box: { width: 14, height: 14, margin: 2, borderRadius: 3, borderWidth: 1.5, borderColor: colours.muted },
  dot: { width: 8, height: 8, borderRadius: 4, marginHorizontal: 6, backgroundColor: colours.line },
  dotHere: { backgroundColor: colours.accent },
  here: { fontFamily: Fonts.sansBold },
  under: { marginTop: Spacing.two + 2 },
}));
