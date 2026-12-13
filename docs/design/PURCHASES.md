# Purchases in the iPhone app

How a plan bought through Apple becomes a plan in the game. The code is
`engine/src/paracosm/billing/appstore.py`, and the books it writes in are the same ones
Telegram Stars use (`billing/sales.py`).

Status: built and tested against the purchase provider's documented shapes. **Not yet run
against Apple or the provider themselves**: that needs the Apple Developer account.

## Who does what

| Who | Does |
| --- | --- |
| Apple | Takes the money, renews, refunds, and is where a plan is changed or stopped |
| The purchase provider (RevenueCat) | Checks Apple's receipts and keeps what each buyer holds. Free under $2,500 a month of sales, then 1% |
| The app | Shows the store's own prices, starts a purchase, then tells the game "look now" |
| The game | Asks the provider what a buyer holds, and writes that down as a plan, a payment and a grant |

The game never sees a receipt and never decides whether one is real.

## The rule: ask, do not guess

With Stars the game is asked before a buyer pays, and can say no. A store asks nobody.
So the game is never told "a renewal happened" and left to work out what that means. It
asks the provider for the whole present state of a buyer and makes its books match:

- **The app asks** after a purchase or a restore (`POST /v1/store/sync`).
- **A notice asks.** The provider sends one when something changes
  (`POST /v1/store/notice`). The notice is written down, answered at once, and leads to
  the same question as a job. Only three things are taken from the notice itself: which
  buyers to ask about, what a charge brought in, and that a charge was refunded.
- **Time asks.** When a plan's paid month runs out, the game asks once more before it
  ends the plan, so a renewal whose notice never came is still found.

A notice that comes twice, late, out of order or not at all therefore does no harm. That
is the provider's own advice for its notices.

## What is believed, and from whom

A notice is heard only if it proves where it came from. Two proofs can be set, and every
one that is set must hold: the `Authorization` value chosen in the provider's dashboard,
and the provider's signature over the body exactly as sent (HMAC-SHA256, not older than
five minutes). With neither set, the address answers 404 and no notice is listened to.

Keys are in the keys file, never in the settings:

| Key | For |
| --- | --- |
| `REVENUECAT_SECRET_KEY` | Asking. Without it nothing is sold in the app |
| `REVENUECAT_WEBHOOK_AUTH` | The `Authorization` a notice must carry |
| `REVENUECAT_WEBHOOK_SECRET` | The secret a notice must be signed with |

## Who a buyer is

The provider knows a buyer by a name the game makes up (`su_...`), handed to the app with
the Plans screen. It is one of the player's identities, not their account id: the
provider's records and the game's cost ledger share no name. It stays the same when an
app account is joined to a Telegram one, so the plan follows the account, and the app
goes on buying under the same name.

## What the books say

| At the store | In the game |
| --- | --- |
| A first charge | A payment, a plan, a grant; a Founder number while there are any; the player is thanked |
| A renewal | A second payment; the plan and its month move on |
| Renewal turned off | The plan is kept to the end of what was paid, with no grace, then ends |
| A charge that fails | The plan is kept for the store's own grace if it has one, and for the game's two days if not |
| A refund | The payment is marked, the plan ends at once, the grant is revoked |
| Moving up | The smaller plan ends now and the bigger begins: two plans in the books, one in force |
| Moving down | The bigger plan runs its month out, then the smaller begins |
| Restore on a new phone | The plan moves to the new account. One charge, paid once, one Founder number |
| Something bought once | A payment and a credit (or a day pass). Its refund is known only from a notice |
| A sandbox purchase | Nothing, unless `apple.accept_sandbox` is on: then it gives what it would, is booked as worth nothing, and ends when the setting goes off |

What a charge brought in is the notice's own figure (the price, less the store's share
and the tax it kept). Until a notice says, it is an estimate: the list price less 15%.
Revenue still counts only when a statement confirms it.

## One account, two platforms

A plan follows the account onto either platform, and is managed where it was bought.

- A player with a plan from the app sees it in Telegram's `/plans`, with where to change
  it and no buttons. A Stars checkout for another plan is refused before anything is
  charged.
- A player with a plan from Telegram sees it on the app's Plans screen, and is not
  offered another.
- If two are bought all the same (a second phone, an old screen), both are written down,
  the bigger is in force, the player is told how to stop either, and the maker is told.
  Neither can be stopped from the game: only the buyer can.

Deleting an account asks the provider to delete what it holds on the buyer too. It does
not cancel an Apple subscription: only the buyer can, and the app says so before they
delete.

## Switching it on

Its own switch, off: `paracosm switch apple_payments on`. `paracosm doctor` has a line,
"app purchases", that says whether the game can ask and whether it is told.

## What the tests show

`engine/tests/test_appstore.py`, against a stand-in for the provider that answers in the
shapes its documentation gives: a first purchase; a renewal by notice; stopping, changing
one's mind, and running out; a failed charge with and without the store's grace, and its
recovery; a refund; moving up and down; a renewal whose notice never comes; an old notice
arriving late; a one-off, its refund, and a refund the game has no record of; unsigned,
forged, stale and mis-signed notices; no proof configured at all; a sandbox purchase with
the setting off, on, and off again; the provider being down; a restore onto a new phone;
a plan from the app seen in Telegram and the reverse; two plans at once; and deleting an
account.

## What is not known until it runs for real

- Whether the provider's answers match its documentation in every field. The stand-in
  was written from the documentation, not from recorded answers.
- How Apple's sandbox renews (it runs a "month" in minutes), and whether the game's
  two-day grace behaves sensibly at that speed.
- What a refund of something bought once looks like in the provider's answer. Today its
  refund is taken from the notice alone.
