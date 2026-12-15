/** The five places, always one tap away. */

import { router, usePathname } from 'expo-router';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Icon, type IconName } from '@/components/icon';
import { Colors, Fonts, MaxContentWidth, Spacing } from '@/constants/theme';

const PLACES: readonly { href: '/' | '/story' | '/table' | '/passport' | '/more'; label: string; icon: IconName }[] = [
  { href: '/', label: 'Shelf', icon: 'shelf' },
  { href: '/story', label: 'Story', icon: 'story' },
  { href: '/table', label: 'Table', icon: 'table' },
  { href: '/passport', label: 'Passport', icon: 'passport' },
  { href: '/more', label: 'More', icon: 'more' },
];

export function BottomBar() {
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
              <Icon name={place.icon} size={22} colour={here ? Colors.accent : Colors.muted} />
              <Text style={[styles.label, here && styles.here]}>{place.label}</Text>
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  bar: {
    backgroundColor: Colors.background,
    borderTopWidth: 1,
    borderTopColor: Colors.line,
    alignItems: 'center',
  },
  row: { flexDirection: 'row', width: '100%', maxWidth: MaxContentWidth, paddingTop: Spacing.one + 2 },
  tab: { flex: 1, minHeight: 52, alignItems: 'center', justifyContent: 'center', gap: 3 },
  label: { color: Colors.muted, fontFamily: Fonts.sansMedium, fontSize: 11, lineHeight: 14 },
  here: { color: Colors.accent, fontFamily: Fonts.sansBold },
});
