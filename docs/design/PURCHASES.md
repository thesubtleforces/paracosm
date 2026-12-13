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
one that is set must hold: the `Authorization` value the provider is given to send, and
the provider's signature over the body exactly as sent (HMAC-SHA256, not older than five
minutes). With neither set, the address answers 404 and no notice is listened to. The
word `Bearer` in front of the value adds nothing to it: a notice that carries the value
with it or without is the same notice.

Keys are in the keys file, never in the settings:

| Key | For |
| --- | --- |
| `REVENUECAT_SECRET_KEY` | Asking. Without it nothing is sold in the app. A secret key of the provider's first API (V1): its two versions' keys do not work across |
| `REVENUECAT_APP_KEY` | The app's own public key (`appl_...`), which the game hands to the app. No secret; kept here so that one command sets them all |
| `REVENUECAT_WEBHOOK_AUTH` | The `Authorization` a notice must carry. One unbroken value with no spaces, so that it reads the same in a form, a keys file and a shell |
| `REVENUECAT_WEBHOOK_SECRET` | Optional: the secret a notice must be signed with, if signing is turned on at the provider |

## Who a buyer is

The provider knows a buyer by a name the game makes up, handed to the app with the Plans
screen. It is one of the player's identities, not their account id: the provider's
records and the game's cost ledger share no name. It stays the same when an app account
is joined to a Telegram one, so the plan follows the account, and the app goes on buying
under the same name.

The name is a random UUID. That is the one shape the provider can also hand to Apple with
each purchase, so that word which reaches the provider from Apple first (a refund of
something bought once, most of all) still says whose purchase it was.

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

## The Plans screen

`app/src/app/plans.tsx`. What a plan gives comes from the game (`GET /v1/plans`). What it
costs comes from the store, in the store's own words, and a thing the store has no price
for is not offered. The screen carries what Apple asks to be beside a subscription: its
name, its price and length, the sentence saying it renews until cancelled and where to
cancel, links to the terms and the privacy notice, and "Restore purchases".

After a purchase or a restore the app decides nothing. It asks the game to look
(`POST /v1/store/sync`) and shows what the game says. If the game cannot reach the
provider, the buyer is told their purchase is safe and will show shortly, and the game
asks again by itself.

The store's own code is in one file, `app/src/lib/purchases.native.ts`, which only the
iPhone build includes. The web build has `purchases.ts` in its place, which can buy
nothing, and `app/scripts/site.sh` fails if any of the store's code is found in the
pages it makes. Inside Telegram and in a browser the screen shows where the player
stands and says where a plan is bought.

Its tests (`app/tests/plans.test.tsx`) stand in for the store: prices and what each plan
gives; buying, then asking the game; closing the store's sheet; the store unreachable; a
refused purchase; restoring; a plan held through Telegram; nothing on sale; and a product
the store has no price for.

## Setting it up, and switching it on

Two commands, and they are deliberately two.

**`paracosm purchases on` sets it up and sells nothing.** It asks for two keys from the
provider's "API keys" page, tries each against the provider before anything is written
down, and saves them in the keys file with a third value it makes itself:

| It asks for | How it is tried |
| --- | --- |
| A secret key, version V1 (hidden as it is pasted) | The provider is asked about a buyer made up for the purpose, and then to delete that buyer. Being able to delete is what makes a key secret. A key of the other version, a developer's own key, and the app's public key pasted here by mistake are each refused in those words |
| The app's own public key | It must *not* be able to delete: a secret key saved here would be handed to every phone that has the app, so one is refused whatever it is called. If the provider does not answer to the key as an app's key (a key copied in part looks like this), it is kept with a warning, and `--again` asks for it once more |

It then prints the two values to paste into the provider's notices form (Integrations,
Webhooks, "Add new configuration"): the game's address for notices, and the
`Authorization` value. That value is made by the command, kept across runs, and shown
again whenever the command is run, so a form filled in once goes on working. A buyer made
up for a try is always deleted again; one left behind by a key that may not delete is
taken away by the next key that may.

Why a form and not the provider's API: creating the notice configuration by API needs a
key of the provider's *second* version, and the game asks what a buyer holds through the
first, which is the one the provider's own page on notices recommends for that. Two
secret keys of two kinds would be a worse thing to ask for than two pasted values.

**`paracosm purchases` says where it stands**, from what is written down, asking the
provider nothing: whether the game holds the key, whether a notice has been heard and
when, whether the last one was turned away (the value in the form is not the one the game
holds), whether the app is handed its key, and how many plans are held through the app.
Sending a test event from the provider's page and running this is the whole check that
notices arrive. A turned-away notice is written down once a minute at most, because
anybody can knock at that address.

**`paracosm switch apple_payments on` starts the selling**, and is the maker's to turn.
`paracosm purchases off` stops it again; plans already bought go on being renewed,
stopped and refunded as Apple says. `paracosm doctor` has a line, "app purchases", that
says whether the game can ask, whether it is told, and whether the app has its key.

The app is handed the provider's public key by the game, so one build of the app serves
wherever the game lives. (`apple.sdk_key` in the settings still works, for a copy of the
game with no keys file.)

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

And for the set-up command, against a stand-in for the provider's front door that treats
keys as its own pages say it does: both keys tried and saved, with what was in the keys
file before left as it was; neither key ever printed; running it again asks nothing and
shows the same value; nine keys that will not do, each refused in its own words with
nothing saved; a secret key that can never be saved as the one handed to phones; an
app's key the provider does not answer to, kept with a warning; the provider down; and
the status line through nothing heard, a notice turned away, a test heard and a real
notice heard.

## What is not known until it runs for real

- Whether the provider's answers match its documentation in every field. The stand-in
  was written from the documentation, not from recorded answers.
- Whether the provider answers a public key that asks about a buyer from a server the way
  it answers the app. `paracosm purchases on` treats "no" as a warning and not a refusal
  for that reason. What it refuses outright rests on the provider's own account of its
  keys: only a secret key may delete a customer.
- How Apple's sandbox renews (it runs a "month" in minutes), and whether the game's
  two-day grace behaves sensibly at that speed.
- What a refund of something bought once looks like in the provider's answer. Today its
  refund is taken from the notice alone.
