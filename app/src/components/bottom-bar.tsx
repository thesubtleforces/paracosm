/** The five places, always one tap away. */

import { router, usePathname } from 'expo-router';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Colors, MaxContentWidth, Spacing } from '@/constants/theme';

const PLACES = [
  { href: '/', label: 'Home', mark: '🏠' },
  { href: '/story', label: 'Story', mark: '📖' },
  { href: '/table', label: 'Table', mark: '🗺' },
  { href: '/passport', label: 'Passport', mark: '🛂' },
  { href: '/more', label: 'More', mark: '☰' },
] as const;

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
              <Text style={styles.mark}>{place.mark}</Text>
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
    backgroundColor: Colors.surface,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: Colors.line,
    alignItems: 'center',
  },
  row: { flexDirection: 'row', width: '100%', maxWidth: MaxContentWidth },
  tab: { flex: 1, minHeight: 52, alignItems: 'center', justifyContent: 'center', gap: 2 },
  mark: { fontSize: 18 },
  label: { color: Colors.muted, fontSize: 12 },
  here: { color: Colors.accent, fontWeight: '700' },
});
