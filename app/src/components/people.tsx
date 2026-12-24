/**
 * The people a story's hero has met: a line under the scene that introduced one, and all
 * of them gathered on the table's page.
 *
 * The game says who they are, and only once a scene has named them: nobody a story has
 * not introduced is ever sent here. A face is shown where the game has one. Where it has
 * none the arch holds the story's own light, and where nobody has one the people are a
 * plain list, because a row of the same glow says nothing.
 */

import { useState } from 'react';
import { Text, useWindowDimensions, View } from 'react-native';

import { Arch } from '@/components/arch';
import { Body, Card, Muted } from '@/components/ui';
import { Fonts, MaxContentWidth, Spacing } from '@/constants/theme';
import type { Look, Person } from '@/lib/api';
import { makeStyles } from '@/lib/look';

/**
 * A face is drawn in the story's own hand-made style, which leaves a margin of its own:
 * the edge of the paper, the border of a print. It is shown a little larger than the arch
 * so that the margin falls outside it. The game's own number: `faces.ZOOM`.
 */
export const FACE_ZOOM = 1.19;

/** Where the face of a hero of the player's own is kept: drawn on the game's machine as
 *  the people of a story are, margins and all, where a story's ready heroes ship trimmed. */
const OWN_FACE = '/v1/kept/hero/';

/** How much larger than its arch a hero's face is shown: a drawn one as much as anyone
 *  drawn there, one that shipped with its story not at all. */
export function heroZoom(face: string): number | undefined {
  return face.includes(OWN_FACE) ? FACE_ZOOM : undefined;
}

type Showing = {
  /** Where a picture's relative address is made whole. */
  absolute: (url: string) => string;
  /** The player's sign-in, for a face the game keeps for them alone. */
  token: string;
  look?: Look | null;
};

type Met = { name: string; who: string; face: string };

/**
 * Under the scene that introduced someone: "You have met", their name, their face. A
 * scene that brings several in at once (a finale does) says it once, with all of them in
 * one card, two abreast: a card each would push the scene's choices off the screen.
 */
export function MetRows({ met, absolute, token, look }: { met: Met[] } & Showing) {
  const styles = useStyles();
  if (met.length === 0) return null;
  const face = (person: Met) => (
    <Arch
      width={46}
      rise={1.17}
      uri={person.face ? absolute(person.face) : ''}
      token={token}
      zoom={FACE_ZOOM}
      face
      look={look}
      testID="met-face"
    />
  );
  if (met.length === 1) {
    const [person] = met;
    return (
      <View
        style={styles.met}
        testID="met"
        accessible
        accessibilityLabel={`You have met ${person.name}, ${person.who}`}>
        {face(person)}
        <View style={styles.fill}>
          <Muted style={styles.small}>You have met</Muted>
          <Text style={styles.name}>{person.name}</Text>
        </View>
      </View>
    );
  }
  return (
    <View style={styles.metSeveral} testID="met-several">
      <Muted style={styles.small}>You have met</Muted>
      <View style={styles.metGrid}>
        {met.map((person) => (
          <View
            key={person.name}
            style={styles.metOne}
            testID="met"
            accessible
            accessibilityLabel={`You have met ${person.name}, ${person.who}`}>
            {face(person)}
            <Text style={[styles.name, styles.fill]}>{person.name}</Text>
          </View>
        ))}
      </View>
    </View>
  );
}

/** Everyone the story has introduced so far, in the order they were met. */
export function People({ people, absolute, token, look }: { people: Person[] } & Showing) {
  const styles = useStyles();
  const { width } = useWindowDimensions();
  // How wide the row of faces really is, once it has been laid out. Until then it is
  // reckoned from the page's column, a little short: two that are a hair too wide for
  // their row would stand one above the other.
  const [measured, setMeasured] = useState(0);
  if (people.length === 0) return null;
  const faces = people.some((person) => person.face);
  const inside = measured || Math.min(width, MaxContentWidth) - Spacing.three * 4 - 4;
  // Two abreast on a phone, three where there is room.
  const across = inside >= 480 ? 3 : 2;
  const each = Math.floor((inside - Spacing.three * (across - 1)) / across);
  return (
    <Card>
      <Text style={styles.heading} accessibilityRole="header">
        People you have met
      </Text>
      {faces ? (
        <View style={styles.grid} onLayout={(event) => setMeasured(Math.floor(event.nativeEvent.layout.width))}>
          {people.map((person) => (
            <View key={person.name} style={[styles.person, { width: each }]} testID="person">
              <Arch
                width={each}
                uri={person.face ? absolute(person.face) : ''}
                token={token}
                zoom={FACE_ZOOM}
                face
                look={look}
                label={person.face ? `${person.name}, ${person.who}` : undefined}
                testID="person-face"
              />
              <Text style={styles.name}>{person.name}</Text>
              {person.who ? (
                // Who they are, kept short beside a face: the scene said the rest.
                <Body style={styles.who} numberOfLines={4}>
                  {person.who}
                </Body>
              ) : null}
              {person.where ? <Muted style={styles.small}>{person.where}</Muted> : null}
            </View>
          ))}
        </View>
      ) : (
        people.map((person) => (
          <View key={person.name} style={styles.line} testID="person">
            <Text style={styles.name}>{person.name}</Text>
            {person.who ? <Body style={styles.who}>{person.who}</Body> : null}
            {person.where ? <Muted style={styles.small}>{person.where}</Muted> : null}
          </View>
        ))
      )}
    </Card>
  );
}

const useStyles = makeStyles((colours) => ({
  heading: { color: colours.text, fontFamily: Fonts.bookMedium, fontSize: 20, lineHeight: 25 },
  met: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.three - 4,
    paddingVertical: Spacing.two + 2,
    paddingHorizontal: Spacing.three - 4,
    borderRadius: 14,
    borderWidth: 1,
    borderColor: colours.line,
    backgroundColor: colours.raised,
  },
  metSeveral: {
    gap: Spacing.two,
    paddingVertical: Spacing.two + 2,
    paddingHorizontal: Spacing.three - 4,
    borderRadius: 14,
    borderWidth: 1,
    borderColor: colours.line,
    backgroundColor: colours.raised,
  },
  metGrid: { flexDirection: 'row', flexWrap: 'wrap', rowGap: Spacing.two + 2 },
  // Two to a row, whatever the card's width.
  metOne: { width: '50%', flexDirection: 'row', alignItems: 'center', gap: Spacing.two + 2, paddingRight: Spacing.two },
  fill: { flex: 1 },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.three },
  person: { gap: Spacing.one + 2 },
  line: { gap: Spacing.half },
  name: { color: colours.text, fontFamily: Fonts.sansBold, fontSize: 16, lineHeight: 21 },
  who: { fontSize: 14, lineHeight: 19 },
  small: { fontSize: 12.5, lineHeight: 17 },
}));
