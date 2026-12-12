# Telegram Stars: what the Bot API gives a selling bot

Read on 12 December 2026 from `core.telegram.org/bots/api` and its changelog. The newest
version then was Bot API 10.5 (22 November 2026). This is the reference the payment code is
written against. Check it again before changing that code: the API moves.

## Selling

| Call | What matters |
| --- | --- |
| `createInvoiceLink` | `currency` is `"XTR"`, `provider_token` is an empty string, `prices` holds exactly one item. `payload` is ours: 1 to 128 bytes, never shown to the buyer. For a subscription, `subscription_period` must be exactly `2592000` (30 days), and the price may not exceed 10,000 Stars |
| `sendInvoice` | The same rules for Stars. Tips, shipping and contact fields are ignored or unsupported |
| `answerPreCheckoutQuery` | Must be answered within **10 seconds**. `ok` true or false; `error_message` is required with false and is shown to the buyer |

There is one price per invoice link and one period, 30 days. A different price is a
different link.

## What arrives

| Update | Fields | Meaning |
| --- | --- | --- |
| `pre_checkout_query` | `id`, `from`, `currency`, `total_amount`, `invoice_payload` | The buyer pressed Pay. Nothing has been charged yet |
| `message.successful_payment` | `currency`, `total_amount`, `invoice_payload`, `telegram_payment_charge_id`, `provider_payment_charge_id`, and for a subscription `subscription_expiration_date` (Unix time), `is_recurring`, `is_first_recurring` | A charge went through: the first payment, or a renewal with a new expiry date |
| `message.refunded_payment` | `currency` (always `XTR`), `total_amount`, `invoice_payload`, `telegram_payment_charge_id` | A payment was refunded |
| `subscription` (since 10.2, July 2026) | `user`, `invoice_payload`, `state` | A subscription changed: `"canceled"` (the user cancelled), `"active"` (the user turned a cancelled one back on) or `"failed"` (a payment failed) |

A renewal is a `successful_payment` like any other, told apart by `is_recurring` without
`is_first_recurring`. The `subscription` update carries no charge id and no date: the
subscription it speaks of is found by its user and its payload.

## Looking back, and giving back

| Call | What matters |
| --- | --- |
| `getStarTransactions` | `offset`, `limit` (1 to 100). Chronological. Each `StarTransaction` has `id`, `amount`, `date`, and `source` for money in or `receiver` for money out. For a buyer's payment the `id` equals `telegram_payment_charge_id`; a refund carries the same `id` as the payment it refunds. `source` is a `TransactionPartnerUser` with `transaction_type` (`"invoice_payment"` for ours), `user`, `invoice_payload` and `subscription_period` |
| `refundStarPayment` | `user_id`, `telegram_payment_charge_id`. Refunds are in Stars |
| `editUserStarSubscription` | `user_id`, `telegram_payment_charge_id`, `is_canceled`. True stops renewal and leaves the subscription active to the end of the period; false lets the user turn back on one the bot cancelled |
| `getMyStarBalance` | The bot's balance |

A chargeback through Apple or Google takes the Stars back from the bot's balance, and
Telegram says it cannot control that.

## What this means for the engine

1. **Access comes from the stored expiry date**, never from "we saw a payment". Each
   `successful_payment` writes the new `subscription_expiration_date`; access runs to that
   date plus a short grace.
2. **Every payment is recorded by its charge id**, so the same update delivered twice, or
   found again by `getStarTransactions`, grants once.
3. **At every start the bot reads `getStarTransactions` and grants what it missed.**
   Telegram holds undelivered updates for only 24 hours, so a renewal that arrived during
   a longer outage is otherwise lost. A transaction says who paid, what for (the payload)
   and that it was a subscription, but not the new expiry date: for a renewal found this
   way the expiry is the transaction's date plus 30 days.
4. **One user can hold several subscriptions to one bot.** Telegram does not stop a second
   purchase, so the pre-checkout answer must: a buyer who already has a plan is refused a
   second, and offered the upgrade instead.
5. **The pre-checkout answer is on a fast path** that never waits behind a turn, and it
   checks the payer and the current price against the payload before saying yes.
6. **A failed renewal** (`state: "failed"`) usually means the buyer's Star balance was
   short. A reminder three days ahead gives them the chance to top up.
7. **Staging uses 1-Star prices.** A refund returns Stars, not dollars.

## Not in the API

- Proration, trials, annual periods, or changing a subscription's price in place. An
  upgrade is a new subscription and a cancellation of the old one.
- Any way to charge without the buyer pressing Pay.
- Topics in private chats and the 15% fee on Star purchases they bring are a BotFather and
  terms matter. The API pages read here do not state the fee; `doctor --live` fails if the
  bot reports topics enabled.

## Still to be seen on a real bot

The payment code is tested against a fake Telegram built from the pages above. These are the
things the pages do not settle. The payment test (`paracosm paytest on`, then `/paytest` in
the maker's chat with the test bot) puts each of them to Telegram itself for 1 Star and
writes down what came back; `paracosm report` carries the answers. Questions 2, 4 and 5 are
answered in the five minutes the test takes. Questions 1 and 3 need a renewal, so the test
ends by leaving one 1-Star plan running, and the game goes on writing down the shape of
every payment message for as long as it is not a production game.

1. Does a renewal send a `pre_checkout_query`? The code says yes to one for a plan the buyer
   holds, and tells a renewal from a second purchase by `is_first_recurring` on the charge.
2. Does `editUserStarSubscription` with `is_canceled` true also send a `subscription` update?
   The code marks the plan cancelled when the call succeeds, and an update changes nothing.
3. After `state: "failed"`, does Telegram try the charge again? The code keeps the plan
   through a two-day grace and lets the buyer subscribe afresh at once.
4. The error text for refunding a charge twice. The code treats any description containing
   `ALREADY_REFUNDED` as done.
5. Whether the same invoice link can be paid twice by one user while their subscription
   runs. If it can, the second charge is refunded by the game on its own.
