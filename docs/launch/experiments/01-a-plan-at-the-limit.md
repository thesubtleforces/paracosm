# Card 1. A plan at the limit

| | |
| --- | --- |
| Backlog item | 1 |
| Question | Will at least five of the people already playing pay for a plan when they reach a limit they have already hit? |
| Who | Founders first: the pilot players, who have been playing on a full plan for free. Then anyone who has finished a story |
| What they are offered | "Continue this story": Resident at 250 Stars ($4.99) or Worldbuilder at 750 Stars ($14.99), for 30 days, with every allowance stated before they pay |
| Where they see it | At the ending of a free short story, and when a free limit is reached. Never in the middle of a scene, and never beside a hard moment |
| Runs for | 28 days from the day payments open |
| Budget | The test may cost at most $10 more than it brings in |
| Passes if | 5 or more different players hold a paid plan on day 28 |
| Also watched | Fewer than 1 payment in 20 refunded |

## Why this is the first test

The pilot players were given the Worldbuilder plan for free while the doors were closed.
When that month ends (`paracosm founder pilots --yes --days 30` set it), each of them is
a Visitor again: short stories, two new ones a week. That is the limit "they have
already hit". The test is whether what they had is worth paying to keep.

It is a fair test only if the game was good enough to miss. So it does not start until
the gates before it hold: `paracosm gates payments`.

## Start it

```sh
paracosm gates payments                    # every line must hold
paracosm switch payments_enabled on        # a plan can be bought by someone who asks
paracosm switch offers_enabled on          # and is shown at an ending and at a limit
```

Write the date down. Day 28 is the day to read the result.

## Read it

| To see | Run |
| --- | --- |
| The verdict | `paracosm gates review` |
| Who is paying, and for what | `paracosm plans` |
| Every payment and what became of it | `paracosm payments` |
| What was received, and what serving them cost | `paracosm stats --days 28`: the lines "Money" and "Spent" |
| What each plan leaves after its real costs | `paracosm econ --measured` |
| Whether Telegram's list agrees | `paracosm reconcile` |

## The budget, and how it is kept

Showing an offer costs nothing. What costs money is serving what was bought, and that is
capped by the plan itself: the allowances are the limits, and using every one of them
costs at most about two thirds of what the plan brings in. So five paying players cannot
cost more than they pay.

The $10 is for what could still go wrong: the longer stories of players who take a
plan and then ask for their Stars back. `paracosm stats --days 28` shows it: "Money" is
what was received, and under "Spent" the `paid_play` line is what paying players'
stories cost. If that line is ever more than $10 above what was received, stop and look.

The month the pilot players were given is not part of this test's budget. It is booked
with free play, which has its own limit (`paracosm budget`).

## What ends it early

| If | Do |
| --- | --- |
| A purchase is taken and not delivered | `paracosm switch sales_stopped on`, refund it, and find out why before anything else |
| More than 1 payment in 20 is refunded | Stop the offers (`paracosm switch offers_enabled off`). People who ask can still buy. Read the desk for why |
| The game trips `sales_stopped` by itself | It does this when it is unwell. `paracosm health` says what is wrong |
| A player says the offer came at a bad moment | Tell whoever builds the game where. The offer is meant to appear only at an ending or a limit |

## Decide

| On day 28 | Then |
| --- | --- |
| 5 or more are paying, refunds under 1 in 20 | Go on. Graduate the experiment in the treasury with a budget that grows with receipts, and open plans to everyone once new players are coming back (the `returned` gate) |
| 1 to 4 are paying | Ask the Founders who did not pay why not, at the desk, in your own words. Change one thing (the price, what a plan gives, or where the offer appears) and run 28 days again |
| Nobody is paying | The game is not yet worth paying for to the people who know it best. Stop offering. Fix what the desk says, and do not run this again until the cold test's numbers have moved |

## What this card does not tell you

- Whether strangers pay. Founders know you. Card 1 passing is a reason to open payments
  to everyone, not a forecast of what they will do.
- What the Stars are worth in dollars. A Star is booked at $0.013. Whether Stars can be
  cashed out from the United States is not confirmed: until it is, they can buy Telegram
  ads for the bot instead.
