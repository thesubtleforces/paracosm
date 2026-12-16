/**
 * Buying, where there is a store to buy from.
 *
 * This file is the web's, and the web has no store: in a browser, and inside Telegram,
 * nothing is sold by this app. The iPhone's is ``purchases.native.ts``, and it is the only
 * file that brings in the store's own code, so the web build carries none of it.
 */

export type Bought = 'bought' | 'cancelled';

/** Whether this build of the app can buy anything at all. */
export const canBuy = false;

/** Make the store ready for one buyer. */
export async function openStore(_key: string, _buyer: string): Promise<void> {
  throw new Error('There is no store in this version of the app.');
}

/** The store's own price for each product it has, as it wants it shown: "$4.99". */
export async function storePrices(_products: string[]): Promise<Record<string, string>> {
  return {};
}

export async function buy(_product: string): Promise<Bought> {
  throw new Error('There is no store in this version of the app.');
}

export async function restore(): Promise<void> {
  throw new Error('There is no store in this version of the app.');
}
