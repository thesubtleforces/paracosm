import { router } from 'expo-router';

import { Button, Screen, Title } from '@/components/ui';

export default function MoreScreen() {
  return (
    <Screen>
      <Title>More</Title>
      <Button label="🗳 Community: the maker, the board, the news" onPress={() => router.navigate('/community')} />
      <Button label="⭐ Plans" onPress={() => router.navigate('/plans')} />
      <Button label="⚙️ Settings: you, your stories, your data" onPress={() => router.navigate('/settings')} />
    </Screen>
  );
}
