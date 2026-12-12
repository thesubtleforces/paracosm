import { CardView } from '@/components/card-screen';
import { Screen, Title } from '@/components/ui';

export default function PassportScreen() {
  return (
    <Screen>
      <Title>Passport</Title>
      <CardView command="passport" />
    </Screen>
  );
}
