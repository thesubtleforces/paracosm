import { useEffect, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';

import { Body, Busy, Card, Muted, Screen, Title } from '@/components/ui';
import { Colors, Spacing } from '@/constants/theme';
import { ApiError, type TableView } from '@/lib/api';
import { useSession } from '@/lib/session';

function signed(value: number): string {
  return value >= 0 ? `+${value}` : `${value}`;
}

export default function TableScreen() {
  const { api, table } = useSession();
  const [view, setView] = useState<TableView | null>(null);
  const [problem, setProblem] = useState('');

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
        <Body style={styles.goal}>🎯 {story.goal}</Body>
        {story.stakes ? <Muted>At stake: {story.stakes}</Muted> : null}
        {story.saga ? <Muted>The saga: {story.saga}</Muted> : null}
        <Body>
          Chapter {story.chapter.n} of {story.chapter.of}
          {story.chapter.title ? `: ${story.chapter.title}` : ''}
        </Body>
        {story.chapter.objectives.map((objective) => (
          <Body key={objective.label} testID="objective">
            {objective.done >= objective.total ? '☑' : '☐'} {objective.label}
            {objective.total > 1 ? ` (${objective.done} of ${objective.total})` : ''}
          </Body>
        ))}
        {story.clock ? (
          <Muted>
            ⏳ {story.clock.left} {story.clock.unit} until {story.clock.until}
          </Muted>
        ) : null}
        {story.ended ? <Muted>This story has ended.</Muted> : null}
      </Card>

      <Card>
        <Text style={styles.heading} accessibilityRole="header">Map</Text>
        {story.places.length === 0 ? <Muted>Nowhere yet but where it begins.</Muted> : null}
        {story.places.map((place, index) => (
          <View key={place} style={styles.place}>
            <Text style={styles.pin}>{place === story.here ? '📍' : '·'}</Text>
            <Body style={place === story.here ? styles.here : undefined}>
              {index + 1}. {place}
            </Body>
          </View>
        ))}
      </Card>

      {(view.heroes ?? []).map((hero) => (
        <Card key={hero.name}>
          <Text style={styles.heading} accessibilityRole="header">
            {hero.name}
            {hero.mine ? '' : ' (another player)'}
          </Text>
          {hero.concept ? <Muted>{hero.concept}</Muted> : null}
          <Body>
            HP {hero.hp} of {hero.hp_max}
            {hero.conditions.length ? ` · ${hero.conditions.join(', ')}` : ''}
          </Body>
          <Muted>
            {Object.entries(hero.stats)
              .map(([stat, value]) => `${stat[0].toUpperCase()}${stat.slice(1)} ${signed(value)}`)
              .join(' · ')}
          </Muted>
          <Body>
            🎒 {hero.inventory.length ? hero.inventory.join(', ') : 'Carries nothing'}
          </Body>
        </Card>
      ))}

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

const styles = StyleSheet.create({
  heading: { color: Colors.text, fontSize: 17, fontWeight: '700' },
  goal: { color: Colors.accent, fontWeight: '700' },
  place: { flexDirection: 'row', gap: Spacing.two, alignItems: 'baseline' },
  pin: { width: 20, textAlign: 'center', color: Colors.muted },
  here: { fontWeight: '700' },
});
