# Listening, and being seen to listen

How the game keeps its players close to the person who makes it, what that takes from you
each week, and the commands that do it. The code is `engine/src/paracosm/community/` and
`engine/src/paracosm/core/commons.py`.

## What players have

| They send | They get |
| --- | --- |
| `/about` | Who makes the game, in your own words, and the one place to follow |
| `/feedback`, a rating after every ending, `/report` | A note on your desk, with the story it came from |
| `/board` | What you are working on, what was asked for, what shipped, and what you have decided against and why. Anyone who has finished a story has one vote for each thing |
| `/news` | The log of what changed, with the players who asked for it named if they said they may be |
| `/notes` | A choice to hear from you now and then: off unless they turn it on |
| `/me` | Their plan, their stories, their marks, their Founder number |
| `/founders` | The wall: every Founder by number, and by name if they asked to be |

The board never shows a date. A date is a promise, and one person cannot keep many.

## What it asks of you

Five minutes a day at the desk, and about three quarters of an hour a week. Everything else
(counting votes, telling people, remembering who asked) is done for you.

| When | What | How |
| --- | --- | --- |
| Daily | Read the desk and answer | `/desk` in your chat with the bot; reply to a card to answer its player |
| When a note is an idea | Put it on the board | Tap **Put on the board** under its card. Its player is told, and becomes its first vote |
| When something is done | Ship it | `/ship <id> <a line about it>`. Everyone who asked or voted is told, once |
| When the answer is no | Decline it, with the reason | `/decline <id> <why>`. It stays on the board, under "Not going to happen" |
| Weekly | The "asked, shipped, next" post | `paracosm news draft` prints the facts; rewrite them in your own voice, then `paracosm news post` |
| Weekly at most | A note to those who asked for notes | `/note <a few lines>`. The game holds you to one a week |
| Before a week away | Say so | `/away 7`. Players who write are told when you are back; `/back` ends it early |

`/items` lists the board with its ids. `paracosm board` on the server does everything the
chat commands do, and more (`paracosm board --help`).

Nothing leaves the game on its own. `paracosm news publish <id>` shows exactly what would go
to your channel and waits for `--yes`, every time.

## The answer to keep ready

The request that will come loudest is for no limits on content. Put the answer on the board
before anyone asks, in your own words. For example:

```sh
paracosm board add "Stories with no content limits"
paracosm board decline <its id> --reason "This is a game for adults that anyone can show a friend. R-rated on request, never explicit, and a few lines that hold at every rating. That will not change."
```

## Founders

The pilot players and the first hundred to take a plan are numbered, keep their price for as
long as they stay, and are on the wall. `paracosm founder pilots --yes` numbers the pilot
players. Set `[maker] founders_room` to a link and only Founders are shown it.

## Built, and switched off

Both wait until there are enough players for them to be worth opening (about thirty).

- **The Founders' Pick** (`paracosm switch founders_pick on`). Mark the items you could do
  next (`paracosm board pick <id>`); each Founder picks one a month with `/pick`;
  `paracosm board pick-close` moves the winner to Next and says so in the news.
- **The world jam** (`paracosm switch world_jam on`). A player who has finished a story puts
  forward one world a month with `/jam <title>: <a sentence or two>`; others vote;
  `paracosm jam close` names the winner in the news. Making the winner into a starter world
  is your own work, by hand, with their name on it. Entries are held to the same lines as any
  world a player builds, and must be their own.

## When time is short

Drop things in this order: the Founders' Pick, the world jam, the weekly post, notes. Never
the desk's payment questions or safety reports: the desk marks those with a deadline, and
tells you when one is past it.
