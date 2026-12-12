# Card 2. The chronicle

| | |
| --- | --- |
| Backlog item | 2 |
| Question | Will a player pay once, with no subscription, for an illustrated record of a story they have just finished? |
| Who | Anyone who finishes a story, on any plan or none |
| What they are offered | The illustrated chronicle of that story: retold in three chapters, each with a picture of its own, sent in the chat to keep. 100 Stars ($1.99), once |
| Where they see it | On the message a story ends on, beside "Continue this story", and on that story's card in `/saves` |
| Runs for | 28 days from the day payments open |
| Budget | $10 |
| Passes if | 1 chronicle is bought for every 10 stories finished in those 28 days |
| Also watched | Fewer than 1 payment in 20 refunded |

## What it costs to make

One real chronicle was made on 12 Dec and cost $0.19; the price list assumes $0.40. At
100 Stars the game receives about $1.30, so each one leaves about a dollar. At that
margin the $10 budget is reached only by chronicles that plans include for free
(Worldbuilder has one a month) or by mistakes, and `paracosm stats` shows either.

A chronicle is made the moment it is bought and cannot be taken back, so it is never
offered on anything that might have to be refunded for being wrong:

- It is offered only where pictures are on (`paracosm media on`).
- It is not sold for a story built on a named film, show, book or game, unless you
  decide otherwise (`paracosm switch oneoffs_on_inspired on`). Those players can still
  take a copy of the story as a file, free, from `/saves`.
- The button appears only where tapping it leads somewhere: to a chronicle a plan
  includes, or to one that can be bought.

## Start it

```sh
paracosm media on                          # a chronicle needs pictures
paracosm set sell.chronicle true           # put the single purchase on sale
paracosm switch payments_enabled on        # if card 1 has not already done it
```

## Read it

| To see | Run |
| --- | --- |
| The verdict | `paracosm gates review` (the line "chronicles for each finished story") |
| Each one bought | `paracosm payments` |
| What was made and what it cost | `paracosm media` |

## What ends it early

| If | Do |
| --- | --- |
| A chronicle is paid for and does not arrive | `paracosm set sell.chronicle false`, refund it (`paracosm refund <charge id> --yes`), and report it |
| A chronicle shows something it should not | Take it off sale the same way. Send the story's id, not its words, to whoever builds the game |
| The picture service is down | The game stops offering it by itself while pictures are paused |

## Decide

| On day 28 | Then |
| --- | --- |
| 1 in 10 finished stories or better | Keep it. It is the simplest thing the game sells and needs no subscription: say so on the card after every ending |
| Between 1 in 30 and 1 in 10 | Change one thing and run again: show a sample page before asking, or lower the price to 50 Stars |
| Fewer than 1 in 30 | Stop selling it alone. Keep it as something a plan includes |

## What this card does not tell you

- Whether it would sell on the iPhone, where the same purchase would be $1.99 through
  Apple. That is a separate question for after the app's launch.
- Whether a chronicle brings anyone new. It is made to be shown to a friend. The card
  after an ending already counts how often it is opened (`paracosm stats`, "Cards").
