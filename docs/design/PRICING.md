# Pricing, plans and payments

How money works in the engine: what is sold, what each player may do, what happens when a
payment arrives, and what the numbers say. Every price and every allowance is in
`engine/config/tiers.toml`; nothing in the code repeats them.

Offers and payments are behind two switches that ship **off**. Nothing here is live until
the owner turns them on.

## What is sold

| | Visitor | Resident | Worldbuilder | Architect |
| --- | --- | --- | --- | --- |
| Price | Free | 250 Stars ($4.99) | 750 Stars ($14.99) | 1,500 Stars ($29.99) |
| On sale | | Yes | Yes | Built, switched off |
| Stories | Short, 2 new a week | Short, full-length or a Feature, and "continue this story" | Adds an Epic and a world without end | Same |
| Turns every 30 days | | 800 | 800 | 800 |
| Worlds of your own | 1 a week, short | 6 | 5, premium planner | 6, top planner |
| Premium Game Master | | | 250 turns | 350 turns |
| Top writer on endings | | | 10 | 35 |
| Tables | Host 1 a week, 4 seats | 4 seats | 6 seats | 6 seats |

Pictures, voice, cutscenes, step-inside scenes and chronicles have allowances in the price
list and are counted by the same code, but the card a player sees lists only what the game
does today. Their lines are added to the card when those features ship.

Also built and switched off: a day pass (150 Stars), a single chronicle (100 Stars) and a
single step-inside scene (250 Stars). The illustrated chronicle itself is built
(`docs/design/MEDIA.md`): a plan's allowance makes one today wherever pictures are on, and
the single purchase opens when its product is switched on.

## The rules

1. **With no plan a player is a Visitor.** A complete short story at a time; so many new
   ones a week; one world of their own a week; one table to host a week.
2. **A plan gives longer stories and a 30-day allowance.** The allowances are stated before
   purchase and are the only limits. There is no "unlimited" and no hidden ceiling.
3. **When a plan's turns are used up, the player is a Visitor until it renews.** They are
   told under the scene that uses the last one, and warned when a tenth are left.
4. **A story already begun is never stopped** by a weekly limit, a used-up allowance, a
   lapsed plan or a spent free-play budget. Only the next story waits.
5. **A table plays on its host's plan.** A round is one turn of the host's allowance.
6. **Above the allowances is a daily cost backstop** per account: 10 cents for a Visitor,
   and for a plan twice what every one of its allowances costs to serve ($4, $13 and $25
   on the price list of 25 December 2026). A month's allowances may all be used in one
   day, and a renewal may fall in that day, so nothing under that is an error. It does
   not count scenes to step into, which have limits of their own, and it never pauses the
   maker's own account. Only an error can reach it; when one does, play pauses until the
   next day and the maker is told. (Until 25 December 2026 the amounts were $1, $3 and
   $6, set by what an ordinary day costs. One scene costs about $3: the maker's own
   account was paused "until tomorrow" by a story and a scene played on the same day.)
7. **While the doors are closed, everyone let in plays on the pilot's plan** (Worldbuilder
   unless `[access] pilot_plan` says otherwise), paid for from the seed budget's pilot line.
8. **Every story is kept; a plan decides how many are open at once.** `saves` in the price
   list is how many unfinished stories a player may move between (1 for a Visitor, 10 or 20
   on a plan). The others stay on the shelf, closed, until one of the open ones is finished
   or deleted. Nothing is deleted to make room. Branching a story is a plan's.

`Entitlements` (`engine/src/paracosm/billing/entitlements.py`) answers all of this from
three things each time it is asked: the grants a player holds, the price list, and what
they have used. There is no "tier" field to fall out of step.

## Trying each plan yourself

While the doors are closed the maker plays on the pilot's plan like everyone else, and a
plan given by hand only ever raises someone. Neither shows what a Visitor meets, or a
Resident. So the maker can stand as one plan exactly.

| To | Do |
| --- | --- |
| Choose a plan to play as | `/playas` in your own chat with the bot, then tap one. On the server: `paracosm playas resident` |
| Go back to your own standing | `/playas off`, or the last button under `/playas`. On the server: `paracosm playas off` |
| See where you stand | `/plans` in the chat. On the server: `paracosm playas` |

- **That plan and nothing on top.** The pilot's plan, the scenes it carries and any bigger
  plan held are set aside for as long as it runs. `visitor` is no plan at all. A plan that
  is not on sale (Architect) can be tried all the same.
- **Counted from the moment it begins.** A plan's turns, worlds and pictures start with
  nothing used. A Visitor's two stories a week are both still to come.
- **It ends by itself after seven days**, so a test that was forgotten cannot leave the
  account smaller than it was. Choosing another plan ends the one before.
- **It is the maker's own play.** It is booked to the budget line their play was booked to
  before, and is never counted as a sale or a gift.
- **One account, one standing.** The app shows the same when it is opened inside Telegram,
  or once its account is joined to the maker's Telegram one (`/link`).
- **What is switched off stays off.** Trying Architect offers a scene to step into only
  where `paracosm walks on` has opened scenes.

Only the maker's own private chat answers `/playas`. On the server the command also takes
someone else, by their id, for a tester who is to meet what a Visitor meets:
`paracosm playas visitor <id> --days 30`.

## Which budget pays

| Who is playing | Budget line | Limit |
| --- | --- | --- |
| A Visitor | `free_play` (the `pilot` line while the doors are closed) | Set by the maker; see below |
| A player on a plan they bought | `paid_play` | None: the allowances are the limit |
| A player on a plan they were given | `comp_play` | None |

Free play is $50 a month for the first 90 days after the doors open, then $10 plus 30% of
the last 30 days' receipts (`[free_play]` in the config). When the line is spent, new free
stories pause at once and the waitlist stops moving; stories already begun may carry on
until the line is 25% over, so nobody is cut off mid-story.

## How a purchase works on Telegram

1. `/plans` shows where the player stands and, when payments are on, the plans. Tapping one
   opens an order at the price it has for that player and asks Telegram for an invoice
   link. The card says what renews, that paying accepts the terms, and that `/paysupport`
   reaches a person.
2. The buyer presses Pay. Telegram asks the bot "may this buyer pay?" and waits ten
   seconds. That question is answered on a fast path that never waits behind a turn. The
   answer is no, with a reason that says nothing was charged, when: buying is switched off
   or stopped; the link was made for someone else; the price has changed; the product is
   no longer on sale; the account is paused; the order was already paid; or the buyer
   already has that plan or a bigger one.
3. The charge arrives as a message. It is written down under Telegram's own id for it, so
   the same charge told twice (an update delivered again, or found later in Telegram's
   list) counts once. The plan's grant runs to the date Telegram says it is paid up to,
   plus two days' grace while a renewal may still be on its way.
4. Whatever has to happen outside the database is a job that is retried: thanking the
   buyer, asking Telegram to stop a renewal, asking Telegram to refund a charge.

| What Telegram tells the bot | What the game does |
| --- | --- |
| A first charge for a plan | The plan begins; the buyer is thanked; among the first 100 payers, a Founder number |
| A renewal | The date moves 30 days on from where it was, however late the charge came; the allowances start afresh |
| A renewal the bot never heard of (it was down) | Found in Telegram's list of transactions at the next start, and granted |
| The plan was cancelled | It runs to its date, with no grace, and the buyer is told so |
| A cancelled plan was turned back on | It renews again |
| A renewal failed | The plan stays through the grace, the buyer is told why and how to carry on, and it can be bought again at once |
| Nothing at all by the date plus grace | The plan ends; the buyer is told their stories are saved |
| A bigger plan was bought | It starts at once at its full price; the smaller one is asked to stop renewing |
| A smaller plan was chosen | Nothing is charged; the current plan stops renewing, and on the day it ends the buyer is sent the smaller plan's checkout |
| A charge for something already held | Refunded without being asked, the second subscription stopped, the buyer told, a note on the maker's desk |
| A refund, however it was made | What the charge paid for ends at once; an unused single purchase is taken back, a used one is not |
| A payment the game cannot place | Nothing is given; it goes to the maker's desk |

Three days before a renewal the buyer gets one reminder, because a renewal fails when the
Star balance is short.

## Refunds, and what the game does alone

The game refunds on its own only a charge for something the buyer already has. Every other
refund is the maker's decision: `paracosm refund <charge id> --yes`. When a buyer moves up
within 72 hours of paying for the smaller plan, the game puts a note on the desk with the
command to give the earlier charge back, and leaves the decision to the maker.

After two refunds, single purchases are closed on an account. Plans are not: an allowance
caps what a refunded month could have cost.

Sales stop on their own after two unwell health checks in a row (turns failing, messages
waiting too long, jobs overdue) and resume when the game is well. If the game was down, or
unwell, for more than four hours, every plan gets the days back; the days are kept through
renewals and are there when the plan finally ends.

## Founders

The pilot players (`paracosm founder pilots --yes`) and the first 100 payers get a number.
A Founder keeps the price list of the day they joined, for a first plan and for changes of
plan, until a plan of theirs lapses. On Telegram a running subscription keeps its price in
any case: Telegram renews it at the price it was bought at.

## Checking the books

At every start and once a day the bot reads Telegram's own list of Star transactions,
writes down every payment it does not have, and takes note of every refund. A renewal that
arrived during an outage longer than a day is known only from that list.

`paracosm statement <file.csv> --month YYYY-MM` writes every charge and refund of a month
for the treasury. It is the game's own record; revenue counts when Telegram's statement
agrees with it. `paracosm payments` lists payments with their charge ids, and the nightly
backup carries them, so refunds can still be made if the bot itself is lost.

When an account is deleted its plans are asked to stop renewing. The record of each payment
is kept, with the Telegram account that paid, so that it can still be refunded; the random
id that the cost ledger uses for that player is taken off it, so the two can no longer be
tied together.

## What the numbers say

`paracosm econ --defaults` rebuilds these tables from the price list and the assumptions in
`engine/config/econ.toml`.

**The assumptions are a reconstruction.** The pricing was worked out during planning, and
the per-unit costs behind it were not kept. The numbers in `econ.toml` are the set that
reproduces every figure in the launch plan's pricing section. They are estimates from
vendors' price lists on 12 December 2026, to be replaced by measurement.

What a plan leaves of what we receive (Telegram / iPhone):

| Plan | We receive | A typical month costs | Kept | Every allowance used costs | Kept |
| --- | --- | --- | --- | --- | --- |
| Resident | $3.25 / $4.24 | $1.03 | 68% / 76% | $1.95 | 40% / 54% |
| Worldbuilder | $9.75 / $12.74 | $3.87 | 60% / 70% | $6.30 | 35% / 51% |
| Architect | $19.50 / $25.49 | $14.23 | 27% / 44% | $18.08 | 7% / 29% |
| Day pass | $1.95 / $2.54 | | | $1.20 | 38% / 53% |

Architect's row moved on 14 December 2026, when a scene to step into was first built and
run for real. The plan had assumed 63 cents for a scene: its ninety seconds at the
vendor. With its writing, its still and the seconds before its picture arrives it is
about 80 (`docs/research/2026-12-14-step-inside.md`). The row was $9.45, 52% / 63%,
$13.30 and 32% / 48%. Using every allowance now costs 70% of what Telegram pays out,
which is past the two-thirds the other plans keep to. One lever is already built and
switched off: the longer cutscene costs about four cents where the short one costs
twenty (`paracosm switch steered_clips on`, in chats only), which would take about
$1.60 off that row.

It moved again on 15 December 2026, when scenes were moved to the world model the maker
chose (`docs/research/2026-12-15-scene-models.md`). Bought through the reseller, as it
is now, a scene is about **$3.02**: the vendor bills 2.78 cents for every second a scene
is held, and a minute of play is held for about 105 seconds, the half minute its world
takes to build among them. That is an estimate until one real scene has been measured.
The row was $9.79, 50% / 62%, $13.64 and 30% / 46%. **With two such scenes a month,
Architect no longer pays on Telegram**: a subscriber who uses every allowance leaves 7%
of what Telegram pays out. Three ways out, none taken yet, because Architect is not on
sale:

| Lever | What it does to "every allowance used" |
| --- | --- |
| One scene a month in the plan and not two | $15.06: keeps 23% / 41% |
| Buy the model from Alibaba Cloud directly (about $1.80 a scene) | about $15.60: keeps 20% / 39% |
| Both | about $13.84: keeps 29% / 46%, close to where the row stood before |

The single scene at $4.99 is not in doubt: $3.25 reaches the game on Telegram and $4.24
on iPhone, against $3.02.

Where the maker sets stories to offer their last decision as the scene (built 25 December
2026, `paracosm set scenes.at decision`), a scene is about **$2.87**: about 80 seconds on
the vendor's directing model at 3.5 cents a second, and 7 cents to write the moment and
draw its opening picture. `paracosm econ` counts a scene so where stories are set so,
which takes 30 cents off Architect's month. It too is an estimate: no such scene has been
played.

Free play: a newcomer costs about 4.6 cents on a Flash-class model and 11 cents on a
Haiku-class one, so at 2% paying each Telegram payer carries about $2.30 or $5.60 of other
people's play.

What a payer is worth over their stay, after the free play they carry:

| | Resident | Worldbuilder | Architect |
| --- | --- | --- | --- |
| Telegram: 2% pay, 27.5% leave a month | $6 | $19 | $33 |
| iPhone: 1.3% pay, 27.5% leave a month | $8 | $29 | $54 |
| iPhone, leaving 30% faster | $5 | $21 | $40 |
| Telegram: 0.5% pay, 45% leave a month | -$4 | $4 | $12 |

Reach (payers held = new players a month x the share who pay / monthly churn):

| Scenario | New players a month | Payers held | We receive |
| --- | --- | --- | --- |
| Telegram, a cautious first quarter | 150 | 11 | about $70 |
| Telegram, at a reach we cannot count on | 800 | 58 | about $380 |
| iPhone, a slow start | 300 | 11 | about $90 |
| iPhone, at the median for games | 900 | 43 | about $360 |
| iPhone, at the median for all apps | 450 | 47 | about $400 |
| Both, with an engaged community | 200 + 600 | 160 | about $1,300 |

The $375 floor takes about 57 payers on Telegram or 44 on iPhone at a 60 / 33 / 7 mix, and
95 or 63 to keep $375 after the cost of serving them.

### Measured so far

`paracosm econ --measured` uses the cost log instead of an assumption wherever the log has
enough to go on (200 everyday turns; 20 of anything else), and says which numbers are still
assumed. The pre-launch testing in this repository's own cost log is not real play, and is
too little to rely on, but it points one way:

| Cost | Assumed | In the testing log | From |
| --- | --- | --- | --- |
| An everyday turn | $0.0012 | $0.00045 | 182 turns |
| A premium turn | $0.0100 | $0.0067 | 33 turns |
| A world's plan, everyday planner | $0.005 | $0.0017 | 9 calls |
| A world's plan, top planner | $0.15 | $0.19 | 13 calls |

Text costs less than assumed; the top planner costs more. Nothing has been measured for
pictures, voice, clips or step-inside scenes.

**The gate for first payments:** a typical month must keep 50% on Telegram, on measured
costs. `econ --measured` says in one line whether it holds, exits 1 if it does not, and
records that it was run on real play; `doctor` fails payments that are on without that.

## Before first payments

| Check | How |
| --- | --- |
| The seller is named | `[legal] seller` in the config |
| The full terms are linked | `[links] terms` |
| The economics hold on real costs | `paracosm econ --measured` |
| The price list is what you approved | `paracosm plans` |
| One real purchase and refund of each product on the staging bot, at 1-Star prices | A `tiers.toml` for staging, named in `[billing] tiers` |
| Everything else | `paracosm doctor --live` |

Then: `paracosm switch payments_enabled on`, and `offers_enabled on` when offers at an
ending and at a limit should appear.

## Not yet checked against the real Telegram

All of the above is tested against a fake Telegram that follows the Bot API's documentation
(`docs/research/2026-12-12-telegram-stars-api.md`). These need the staging bot:

- whether a renewal sends the "may this buyer pay?" question (the code answers yes to one
  for a plan the buyer holds, and catches a second purchase from the charge itself);
- whether Telegram tells the bot when the bot itself stops a renewal;
- what Telegram does with a subscription after a failed renewal;
- the exact wording of Telegram's errors for a refund already made;
- a Stars cash-out from the US, which is a gate for Telegram payouts.
