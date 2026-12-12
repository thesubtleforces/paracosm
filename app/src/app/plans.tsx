import { CardView } from '@/components/card-screen';
import { Muted, Screen, Title } from '@/components/ui';

export default function PlansScreen() {
  return (
    <Screen>
      <Title>Plans</Title>
      <CardView command="plans" />
      <Muted>A plan can be stopped at any time. Purchases are restored from Settings.</Muted>
    </Screen>
  );
}
