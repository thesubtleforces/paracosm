/**
 * Buying on the iPhone: Apple's store, through the purchase provider's own code.
 *
 * The app does three things with the store and nothing else: it asks what things cost,
 * it starts a purchase, and it asks the store to find what was bought before. It never
 * decides what a purchase gave. After any of them it tells the game "look now", and the
 * game asks the provider itself.
 *
 * This is the only file that brings in the store's code. It has not run on a phone yet.
 */

import Purchases, { type PurchasesStoreProduct } from 'react-native-purchases';

export type Bought = 'bought' | 'cancelled';

export const canBuy = true;

let opened = '';
const known = new Map<string, PurchasesStoreProduct>();

export async function openStore(key: string, buyer: string): Promise<void> {
  if (!key || !buyer) throw new Error('The store is not set up yet.');
  if (opened === `${key}:${buyer}`) return;
  if (!opened) Purchases.configure({ apiKey: key, appUserID: buyer });
  else await Purchases.logIn(buyer); // another account on this phone: its own name at the store
  opened = `${key}:${buyer}`;
}

export async function storePrices(products: string[]): Promise<Record<string, string>> {
  const prices: Record<string, string> = {};
  if (products.length === 0) return prices;
  for (const product of await Purchases.getProducts(products)) {
    known.set(product.identifier, product);
    prices[product.identifier] = product.priceString;
  }
  return prices;
}

export async function buy(product: string): Promise<Bought> {
  const found = known.get(product) ?? (await Purchases.getProducts([product]))[0];
  if (!found) throw new Error('The store does not have that just now.');
  try {
    await Purchases.purchaseStoreProduct(found);
    return 'bought';
  } catch (error) {
    // Closing the store's sheet is a choice, not a failure.
    if ((error as { userCancelled?: boolean | null }).userCancelled) return 'cancelled';
    throw new Error('The purchase did not go through. Nothing was charged unless the App Store says so.');
  }
}

export async function restore(): Promise<void> {
  await Purchases.restorePurchases();
}
