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

## Kept for after launch

Things chosen and deliberately not built yet, so that they are not lost. Each is one
command away from the board, where players can vote for it; the words are yours to change
before you run it, because the board is public.

| What | What it is | What it needs | To put it on the board |
| --- | --- | --- | --- |
| A face for a free player's own hero | Built on 24 Dec for plans that keep characters recognisable (the maker's choice in Review 8): drawn once when the hero is made, kept for them alone, and drawn from in every story after. A free player's hero stands in the plain arch | Under a cent a hero, and up to five a day each at the day's limit, out of the free-play budget | `paracosm board add "A face for every hero you describe" --to considering` |
| An emblem for each player | A sign and a colour each player picks, in place of a photograph: twelve signs, four colours. Drawn on the look's board, put off on 16 Dec until after launch | Nothing to pay for. A place to choose it in Settings, and showing it in three places: beside each seat when a group's table is opened as a page, on the passport, on the Founders' wall. It cannot be drawn in a chat | `paracosm board add "An emblem of your own at the table" --to considering` |
| Typing what you do inside a scene | A scene you step into is buttons only: each is one of the story's own acts. Typing there, as in the story itself, was asked about on 25 Dec and kept by the maker for later, "when the tech is perfected" | A scene model that follows a typed sentence closely enough to be judged by it, the hard-line check on what is typed before the scene sees it, and a referee's reading of it as the answer to the story's last decision | `paracosm board add "Type what you do inside a scene" --to considering` |

## Founders

The pilot players and the first hundred to take a plan are numbered, keep their price for as
long as they stay, and are on the wall. `paracosm founder pilots --yes` numbers the pilot
players. Set `[maker] founders_room` to a link and only Founders are shown it.

## The Daily

One chapter a day that everyone plays alone and then compares. It is free for everyone,
about five turns long, and every player is the same hero.

- **One go each.** `/daily` opens today's chapter. A player who has finished is shown how
  everyone's go ended ("60% “The Light Returns”"), once at least five players have
  finished; before that the card says they are among the first.
- **What most players did is what happened.** When a day is over, the ending most players
  reached is written down. The next chapter of the same serial opens from it, in a line
  under the first scene and in what the narrator is told.
- **A link that opens it.** The card after a finished chapter has a "send to a friend"
  button; the link opens today's chapter for whoever taps it.
- **It leaves no stamp.** It is everyone's chapter, not one player's story, so it is not in
  a passport and has no card of its own.

Nothing reaches a player until you have read it:

| To | Run |
| --- | --- |
| Write a whole week of a serial from a file of premises | `paracosm daily week` (the first week ships: `engine/config/daily-first-week.toml`), or `paracosm daily week --file my-week.toml` |
| Write the next chapter of a serial from a premise | `paracosm daily draft --serial "The Lamp Road" <a sentence or two>` |
| Read a chapter, its opening and how it can end | `paracosm daily show <number>` |
| Let it run | `paracosm daily approve <number>` |
| Write the line a chapter opens with after one ending of the chapter before | `paracosm daily line <number> <ending> <the line>` |
| Take a chapter back | `paracosm daily retire <number>` |
| Write a chapter again | Retire it, then `paracosm daily week` again: it is written afresh from the same premise, in its own place |
| See the chapters, and how today is going | `paracosm daily` |
| Open the Daily, or close it | `paracosm daily on`, `paracosm daily off` |

A chapter costs five to eight cents with the top writer (two whole weeks were written for
real on 12 Dec, for 30 and 36 cents), and a premise that crosses one of the game's lines
or leans on someone else's property is refused before it is kept.

Each chapter's writer is told what the earlier chapters of its serial settled, and which
names they used, so that the same hero meets the same world every night. The first real
week showed why: left alone, the writer gave three different women the same name and
invented the hero's predecessor four different ways.

Chapters run in order. A chapter that is still a draft makes the ones after it wait, so
read them in order. A chapter you retire and do not replace is skipped. When there is no
new chapter the one that has waited longest runs again, so a week in which you write
nothing still has a chapter every day.

It ships switched off. The first week's seven premises ship with it; the chapters
themselves are written on your own server, because a chapter's hidden plan never enters
the repository.

## Reminders

The game writes first only to a player who asked it to (`/me`, "Remind me when a story
waits"), only in their own chat, and only about a story of theirs that is unfinished: once
it has been left for five days, again five days later, and a third and last time five days
after that. Then it says nothing until the player comes back by themselves. A reminder is
one of the game's own lines, costs nothing, and changes nothing in the story. Never to a
table, never during maintenance, never to a closed account or beside a hard moment. The
numbers are under `[nudges]` in the config.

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
