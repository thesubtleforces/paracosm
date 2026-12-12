# The numbers the launch is steered by

Everything here comes from the game's own event log and ledgers, on your own server.
Nothing is sent to an analytics service, and none of it carries a name, an id or anyone's
words.

## How to see them

| To see | Run |
| --- | --- |
| The last seven days, for a person to read | `paracosm stats` |
| Another window | `paracosm stats --days 1` (or `28`) |
| The same numbers for a program (the swarm's Reporter) | `paracosm stats --json` |
| A start link with a label, for one place the game is posted | `paracosm link x-dec12` |
| The labels you have made, and how many players each brought | `paracosm link` |

Each morning, at the first check after 07:00 UTC, the bot sends you "Yesterday in
Paracosm": a few lines of the same numbers. On a day when nobody came and nothing is
waiting at the desk it says nothing. Change the hour with `digest_hour_utc` under `[maker]`
in the config.

## What each number means

**Players.** "Here" is anyone who sent the bot anything in the window. "New" is anyone
whose first message fell in it. The five lines under "new" are a funnel for those new
players only:

| Line | Counts a new player who |
| --- | --- |
| started a story | began one alone, or took a seat at a table |
| reached turn 3 | played the third turn of a story (the point by which they should be able to say what they are after) |
| finished a story | reached an ending, alone or at a table |
| back on 3 separate days | sent the bot something on three different days (UTC) |
| paid | made a payment that was not refunded |

**Stories.** Started and finished in the window, by starter world. Every story a player
built is counted as "custom": its title is the player's own and is never listed.

**Speed.** "Replies" is the time from a move reaching the bot to its answer being shown,
for every move. "First scene" is the same for the move that begins a story. Half of them
are faster than the first figure and 19 in 20 faster than the second.

**Where new players came from.** What followed `/start` the first time someone met the bot:

| Shown as | It was |
| --- | --- |
| no link | nothing: they found the bot themselves |
| a friend's card | the code on a card that a player passed on after an ending |
| an invitation | an invitation you made with `paracosm invite new` |
| a link to a story | a starter world's own id |
| link: *label* | a label you made with `paracosm link` |
| other | anything else |

A start link can carry any word, and a stranger can make one. So a word is only shown if
you registered it as a label; every other word is counted under "other" and never repeated.

**Cards.** Every ending makes a card with a start code. "Made" counts those; "opened"
counts the times someone started the bot from one.

**Money and spending.** Payments, Stars and refunds in the window, and what the models,
pictures and voice cost in it, by budget line. "For each player who was here" is the
window's spend divided by the players who were here. `paracosm budget` shows the limits and
`paracosm econ` rebuilds the pricing tables from the same ledger.

**Heard, desk, safety.** Ratings, notes and reported turns; what is open at the desk and
what is overdue; and how often the fixed safety answers were given.

## The gates

`paracosm stats` ends with the gates it can measure by itself. The others in the launch
plan need a person (can a pilot player state their goal after turn 3?) or a longer window.

| Gate | Wanted | Before |
| --- | --- | --- |
| Stories that reach an ending | 60% | the cold test |
| New players back on three separate days | 15% | payments open to everyone |

The numbers are proposals, kept in one place (`GATES` in `engine/src/paracosm/admin/stats.py`).
