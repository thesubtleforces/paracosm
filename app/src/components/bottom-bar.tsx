/** The five places, always one tap away. */

import { router, usePathname } from 'expo-router';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Icon, type IconName } from '@/components/icon';
import { Fonts, MaxContentWidth, Spacing } from '@/constants/theme';
import { makeStyles, useColours } from '@/lib/look';

const PLACES: readonly { href: '/' | '/story' | '/table' | '/passport' | '/more'; label: string; icon: IconName }[] = [
  { href: '/', label: 'Shelf', icon: 'shelf' },
  { href: '/story', label: 'Story', icon: 'story' },
  { href: '/table', label: 'Table', icon: 'table' },
  { href: '/passport', label: 'Passport', icon: 'passport' },
  { href: '/more', label: 'More', icon: 'more' },
];

export function BottomBar() {
  const styles = useStyles();
  const colours = useColours();
  const path = usePathname();
  const insets = useSafeAreaInsets();
  return (
    <View style={[styles.bar, { paddingBottom: Math.max(insets.bottom, Spacing.one) }]}>
      <View style={styles.row} accessibilityRole="tablist">
        {PLACES.map((place) => {
          const here = place.href === '/' ? path === '/' : path.startsWith(place.href);
          return (
            <Pressable
              key={place.href}
              accessibilityRole="tab"
              accessibilityState={{ selected: here }}
              accessibilityLabel={place.label}
              testID={`tab-${place.label.toLowerCase()}`}
              onPress={() => router.navigate(place.href)}
              style={styles.tab}>
              <Icon name={place.icon} size={22} colour={here ? colours.accent : colours.muted} />
              <Text style={[styles.label, here && styles.here]}>{place.label}</Text>
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}

const useStyles = makeStyles((colours) => ({
  bar: {
    backgroundColor: colours.background,
    borderTopWidth: 1,
    borderTopColor: colours.line,
    alignItems: 'center',
  },
  row: { flexDirection: 'row', width: '100%', maxWidth: MaxContentWidth, paddingTop: Spacing.one + 2 },
  tab: { flex: 1, minHeight: 52, alignItems: 'center', justifyContent: 'center', gap: 3 },
  label: { color: colours.muted, fontFamily: Fonts.sansMedium, fontSize: 11, lineHeight: 14 },
  here: { color: colours.accent, fontFamily: Fonts.sansBold },
}));
