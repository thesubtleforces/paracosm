/**
 * A roll, drawn: one number against one threshold. The die has twenty faces; the bar is
 * those faces in a row, lit from the lowest that works, and the one the die landed on
 * stands taller than the rest. Over it, what was tried. Under it, what the die had to
 * show, what it showed, and what came of it: the order a chat's line says them in.
 *
 * The words are the game's. The bar adds nothing a reader of them lacks, so a screen
 * reader is given one sentence for it and not twenty cells.
 */

import { Text, View } from 'react-native';

import { Icon } from '@/components/icon';
import { Muted } from '@/components/ui';
import { Fonts, Spacing } from '@/constants/theme';
import type { Roll } from '@/lib/api';
import { makeStyles, useColours } from '@/lib/look';

export type Zone = 'fails' | 'close' | 'clean';

/** What each face of the die would have meant for this roll, from 1 to 20. */
export function zones(roll: Pick<Roll, 'needed' | 'works_from'>): Zone[] {
  return Array.from({ length: 20 }, (_, index) => {
    const face = index + 1;
    if (face >= roll.needed) return 'clean';
    return face >= roll.works_from ? 'close' : 'fails';
  });
}

export function RollBar({ roll }: { roll: Roll }) {
  const styles = useStyles();
  const colours = useColours();
  const faces = zones(roll);
  return (
    <View style={styles.strip} testID="roll-bar">
      <View style={styles.what}>
        <Icon name="roll" size={18} colour={colours.muted} />
        {/* What was tried, in the words of the choice or of the move. An older game said
            which strength was tested and the chance it had: nobody who had not sat at a
            tabletop knew what "Presence · 70% chance" was about. */}
        <Text style={styles.tried} testID="roll-what">
          {roll.what || `${roll.stat} · ${roll.chance}% chance`}
        </Text>
      </View>
      <View
        style={styles.bar}
        accessible
        accessibilityRole="image"
        accessibilityLabel={`Needed ${roll.needed}, rolled ${roll.rolled}`}>
        {faces.map((zone, index) => {
          const landed = index + 1 === roll.rolled;
          return (
            <View
              key={index}
              testID={landed ? `roll-landed-${zone}` : undefined}
              style={[styles.face, styles[zone], landed && styles.landed, landed && !roll.works && styles.missed]}
            />
          );
        })}
      </View>
      <View style={styles.row}>
        <Muted style={styles.small}>{`Needed ${roll.needed} · rolled ${roll.rolled_text}`}</Muted>
        <Text style={[styles.verdict, !roll.works && styles.failed]} testID="roll-verdict">
          {roll.verdict.slice(0, 1).toUpperCase() + roll.verdict.slice(1)}
        </Text>
      </View>
    </View>
  );
}

const useStyles = makeStyles((colours) => ({
  strip: { gap: Spacing.two },
  row: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-start', gap: Spacing.two },
  // What was tried has the row to itself, and may run to a second line. Under the bar,
  // the numbers stay on one line and a long verdict ("A natural 20: it works, and better
  // than hoped") is what gives way.
  what: { flexDirection: 'row', alignItems: 'flex-start', gap: Spacing.two - 2 },
  tried: { flex: 1, color: colours.text, fontFamily: Fonts.sansBold, fontSize: 14, lineHeight: 19 },
  small: { fontSize: 13, flexShrink: 0 },
  verdict: { color: colours.accent, fontFamily: Fonts.sansBold, fontSize: 13, flexShrink: 1, textAlign: 'right' },
  failed: { color: colours.muted },
  bar: { flexDirection: 'row', alignItems: 'flex-end', gap: 2, height: 14 },
  face: { flex: 1, height: 8, borderRadius: 2 },
  fails: { backgroundColor: colours.line },
  close: { backgroundColor: colours.accent, opacity: 0.3 },
  clean: { backgroundColor: colours.accent, opacity: 0.55 },
  landed: { height: 14, opacity: 1, backgroundColor: colours.accent },
  missed: { backgroundColor: colours.text },
}));
