/** A page of plain words (the terms, the privacy notice), from its Markdown. */

import { StyleSheet, Text, View } from 'react-native';

import { Body, Muted, Screen, Title } from '@/components/ui';
import { Colors, Fonts, Spacing } from '@/constants/theme';

function plain(text: string): string {
  return text
    .replace(/\*\*(.+?)\*\*/g, '$1')
    .replace(/`(.+?)`/g, '$1')
    .replace(/\[(.+?)\]\((.+?)\)/g, '$1');
}

export function Page({ markdown }: { markdown: string }) {
  const lines = markdown.split('\n');
  const blocks: { kind: 'h1' | 'h2' | 'row' | 'item' | 'p'; text: string }[] = [];
  let paragraph: string[] = [];
  const flush = () => {
    if (paragraph.length) blocks.push({ kind: 'p', text: plain(paragraph.join(' ')) });
    paragraph = [];
  };
  for (const raw of lines) {
    const line = raw.trimEnd();
    if (!line.trim()) flush();
    else if (line.startsWith('# ')) (flush(), blocks.push({ kind: 'h1', text: plain(line.slice(2)) }));
    else if (line.startsWith('#')) (flush(), blocks.push({ kind: 'h2', text: plain(line.replace(/^#+\s*/, '')) }));
    else if (line.startsWith('>')) (flush(), blocks.push({ kind: 'p', text: plain(line.replace(/^>\s*/, '')) }));
    else if (/^\|\s*-/.test(line)) flush();
    else if (line.startsWith('|')) {
      flush();
      const cells = line.split('|').map((cell) => plain(cell.trim())).filter(Boolean);
      blocks.push({ kind: 'row', text: cells.join(' · ') });
    } else if (/^[-*]\s/.test(line.trim())) (flush(), blocks.push({ kind: 'item', text: plain(line.trim().slice(2)) }));
    else paragraph.push(line.trim());
  }
  flush();
  return (
    <Screen>
      {blocks.map((block, index) => {
        if (block.kind === 'h1') return <Title key={index}>{block.text}</Title>;
        if (block.kind === 'h2') return <Text key={index} style={styles.h2} accessibilityRole="header">{block.text}</Text>;
        if (block.kind === 'row') return <Muted key={index} style={styles.row}>{block.text}</Muted>;
        if (block.kind === 'item') {
          return (
            <View key={index} style={styles.item}>
              <Body>•</Body>
              <Body style={styles.grow}>{block.text}</Body>
            </View>
          );
        }
        return <Body key={index}>{block.text}</Body>;
      })}
    </Screen>
  );
}

const styles = StyleSheet.create({
  h2: { color: Colors.accent, fontSize: 18, fontFamily: Fonts.sansBold, marginTop: Spacing.two },
  row: { borderLeftWidth: 2, borderLeftColor: Colors.line, paddingLeft: Spacing.two },
  item: { flexDirection: 'row', gap: Spacing.two },
  grow: { flex: 1 },
});
