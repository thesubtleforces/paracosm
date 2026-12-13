import { router } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';
import { Linking, StyleSheet, View } from 'react-native';

import { Body, Busy, Button, Card, Muted, Screen, Title } from '@/components/ui';
import { Colors, Spacing } from '@/constants/theme';
import { ApiError, type PlansView } from '@/lib/api';
import { buy, canBuy, openStore, restore, storePrices } from '@/lib/purchases';
import { useSession } from '@/lib/session';

/**
 * Where the player stands, and what there is to buy.
 *
 * What a plan gives comes from the game. What it costs comes from the store, in the
 * store's own words, and a thing the store has no price for is not offered. After a
 * purchase the app decides nothing: it asks the game to look, and shows what it says.
 */
export default function PlansScreen() {
  const { api, inTelegram } = useSession();
  const [view, setView] = useState<PlansView | null>(null);
  const [prices, setPrices] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState('load');
  const [said, setSaid] = useState('');
  const [problem, setProblem] = useState('');

  const load = useCallback(async () => {
    try {
      const fresh = await api.plans();
      setView(fresh);
      if (canBuy && fresh.selling && fresh.sdk_key && fresh.store_user) {
        await openStore(fresh.sdk_key, fresh.store_user);
        setPrices(await storePrices([...fresh.plans, ...fresh.extras].map((item) => item.apple)));
      }
    } catch (error) {
      setProblem(error instanceof Error ? error.message : 'Something went wrong.');
    } finally {
      setBusy('');
    }
  }, [api]);

  useEffect(() => {
    void load();
  }, [load]);

  /** Do something at the store, then have the game look. */
  const withStore = async (what: string, act: () => Promise<boolean>, done: (now: PlansView) => string) => {
    setBusy(what);
    setSaid('');
    setProblem('');
    try {
      if (!(await act())) return; // they closed the store's sheet
      const now = await api.storeSync();
      setView(now);
      setSaid(done(now));
    } catch (error) {
      // "The store could not be reached: your purchase is safe" is the game's own sentence.
      setProblem(error instanceof ApiError || error instanceof Error ? error.message : 'Something went wrong.');
    } finally {
      setBusy('');
    }
  };

  const purchase = (product: string, thanks: (now: PlansView) => string) =>
    withStore(product, async () => (await buy(product)) === 'bought', thanks);

  if (!view) {
    return (
      <Screen>
        <Title>Plans</Title>
        {problem ? <Body style={styles.problem}>{problem}</Body> : <Busy label="Asking the game" />}
      </Screen>
    );
  }
  const store = canBuy && view.selling;
  const working = busy !== '';
  return (
    <Screen>
      <Title>Plans</Title>
      <Card>
        {view.lines.map((line) => (
          <Body key={line}>{line}</Body>
        ))}
      </Card>
      {view.sandbox && store ? <Muted>Test purchases: nothing bought here is charged.</Muted> : null}

      {store
        ? view.plans.map((plan) => {
            const price = prices[plan.apple];
            const mine = view.held?.plan === plan.key;
            return (
              <Card key={plan.id}>
                <Body style={styles.strong}>
                  {plan.name}
                  {price ? ` · ${price} a month` : ''}
                </Body>
                <Body>{plan.blurb}</Body>
                {mine ? (
                  <Muted>This is your plan.</Muted>
                ) : !price ? (
                  <Muted>The store does not have this one just now.</Muted>
                ) : view.may_buy_plan ? (
                  <Button
                    kind="accent"
                    testID={`buy-${plan.key}`}
                    disabled={working}
                    label={`Subscribe: ${price} a month`}
                    onPress={() =>
                      void purchase(plan.apple, (now) =>
                        now.held ? `Thank you. You are a ${now.held.name} now.` : 'Thank you. It will show here shortly.',
                      )
                    }
                  />
                ) : null}
              </Card>
            );
          })
        : null}

      {store
        ? view.extras.map((extra) => {
            const price = prices[extra.apple];
            return (
              <Card key={extra.id}>
                <Body style={styles.strong}>
                  {extra.name}
                  {price ? ` · ${price}` : ''}
                </Body>
                <Body>{extra.about}</Body>
                {price ? (
                  <Button
                    testID={`buy-${extra.id}`}
                    disabled={working}
                    label={`Buy: ${price}`}
                    onPress={() => void purchase(extra.apple, () => `Thank you. ${extra.name} is yours.`)}
                  />
                ) : (
                  <Muted>The store does not have this one just now.</Muted>
                )}
              </Card>
            );
          })
        : null}

      {working ? <Busy label={busy === 'load' ? 'Asking the store' : 'One moment'} /> : null}
      {said ? <Body testID="said">{said}</Body> : null}
      {problem ? <Body style={styles.problem}>{problem}</Body> : null}

      {store ? (
        <View style={styles.row}>
          <Button
            testID="restore"
            disabled={working}
            label="Restore purchases"
            onPress={() =>
              void withStore(
                'restore',
                async () => {
                  await restore();
                  return true;
                },
                (now) => (now.held ? `Found: ${now.held.name}.` : 'Nothing to restore was found for this Apple ID.'),
              )
            }
          />
          {view.held?.platform === 'apple' ? (
            <Button testID="manage" label="Change or cancel in the App Store" onPress={() => void Linking.openURL(view.manage)} />
          ) : null}
        </View>
      ) : null}

      <Muted>
        {store || !canBuy || view.held
          ? view.words
          : 'Plans are not on sale in the app yet.'}
      </Muted>
      {!canBuy ? (
        <Muted>
          {inTelegram
            ? 'In Telegram, a plan is bought in your chat with the game: send /plans there.'
            : 'A plan is bought in the iPhone app, or in Telegram: send /plans to the game there.'}
        </Muted>
      ) : null}
      <View style={styles.row}>
        <Button label="Terms" onPress={() => router.navigate('/terms')} />
        <Button label="Privacy" onPress={() => router.navigate('/privacy')} />
        <Button label="Refunds" onPress={() => router.navigate('/refunds')} />
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  strong: { fontWeight: '700' },
  problem: { color: Colors.danger },
  row: { flexDirection: 'row', gap: Spacing.two, flexWrap: 'wrap' },
});
