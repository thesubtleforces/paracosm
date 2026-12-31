# Paracosm engine

The game itself: a small Python service that owns the rules, the dice, the story structure,
the limits and the cost log. A model is asked for one thing only, a scene as structured
data, and everything it returns is checked before a player sees it.

This is a work in progress toward the public launch. What works today is listed under
"What is built"; the rest of the plan is in `docs/launch/` as it lands.

## Try it

**On Telegram, as a private test bot.** One line, on a Linux server or a Raspberry Pi. Get
a token for a new bot from @BotFather (`/newbot`) first, and have your OpenRouter key to hand:

```bash
curl -fsSL https://raw.githubusercontent.com/thesubtleforces/paracosm/claude/practical-euler-fhbdi8/start.sh | bash
```

It asks for the two keys and nothing else, learns who you are when you press Start on the
bot, and starts the game as a service that only you can play. The same line again updates
it. What it does, step by step, is in `deploy/README.md`.

| Add to the line | What happens |
| --- | --- |
| ` -s -- --demo` | A story in the terminal on stand-in models: no keys, nothing spent, nothing installed |
| ` -s -- --dry-run` | Says what it would do, and changes nothing |
| ` -s -- --cheap` | Writes the starter stories with the everyday model: about a cent, not about $1 |
| ` -s -- --foreground` | Runs in the terminal instead of as a service |
| ` -s -- --test-payments` | Puts every price at 1 Star, for you alone, so that buying and refunding can be tried for real. Then send `/paytest` to the bot |

Afterwards the short command `paracosm` does everything else, with no flags or paths to
remember: `paracosm status`, `paracosm logs`, `paracosm budget`, `paracosm report` (a
summary that is safe to paste to whoever is building the game: no keys, ids or anyone's words).

**In a terminal, from this folder.** Python 3.11 or newer; the engine itself needs nothing
installed.

```bash
export PYTHONPATH=src

# A whole story on scripted stand-in models: no network, no key, nothing spent.
python -m paracosm play --fake-llm

# With real models: a key, and the starter worlds' hidden plans, which are written once
# per deployment and are never kept in the repository.
export OPENROUTER_API_KEY=...          # every model can be reached this way
export ANTHROPIC_API_KEY=...           # optional: Claude models are then called directly
python -m paracosm models --ping       # which route each model takes, and whether it answers
python -m paracosm worlds build        # writes the eight hidden plans (about $1.30, once)
python -m paracosm play                # pick a world, or build your own from one sentence

# To work on the engine: the test suite, the linter and the type checker.
pip install -e ".[dev]"
python -m pytest -q && ruff check . && mypy
```

In play, type a number to choose, or type anything you like. `look`, `sheet`, `quests`,
`recap`, `rolls` and `help` are answered by code and cost nothing. `/build <idea>` starts a
story from your own description; `/new` puts the current story back on the shelf.

## Commands

| Command | What it does |
| --- | --- |
| `play` | Play in this terminal. `--world <id>` starts one directly; `--fake-llm` uses scripted models |
| `run` | Run the Telegram bot (needs `PARACOSM_BOT_TOKEN`) |
| `worlds` | List the starter worlds; `worlds build` writes their hidden plans |
| `models` | Show each model's route and each role's chain; `--ping` calls each once |
| `bakeoff` | Give every candidate model the same work and compare them; `--quick` is the nightly check of the models in use, each in its own role; `--dry-run` costs nothing |
| `budget` | Spending against each budget line; `budget export <file.csv>` for the books |
| `plans` | The price list as the game reads it, the money switches, and who is paying |
| `econ` | What each plan costs to serve and what it leaves: `--defaults` from the stated assumptions, `--measured` from the cost log. Exits 1 if the gate for taking payments does not hold |
| `payments`, `refund`, `statement` | Every payment and what became of it; give one back (`--yes`); a month's charges and refunds as a CSV |
| `reconcile` | Check the books against Telegram's own list of Star transactions (the bot also does this at every start and daily) |
| `grant`, `founder` | Give a plan without a payment, or see what a player holds; the Founders, and adding the pilot players |
| `fixtures` | Record real answers from real services for the tests |
| `allow`, `invite`, `switch` | Who may play while the doors are closed; links that let their holders in, through the chat or the app; the launch switches |
| `api` | Run the app's API by itself, with no Telegram bot: for building and testing the app (`--fake-llm` needs no keys) |
| `doctor` | Check everything that should be true before strangers play; `--live` also reads the bot's own settings from Telegram |
| `health` | Is the running bot all right? Exits 0 or 1, for a watchdog |
| `backup`, `restore` | Make, check, encrypt and ship backups; `backup drill` proves one can be restored |
| `drill` | Many chats at once, with faults, and every reply checked; `--break delivery` must make it fail |
| `desk` | Read and answer what players have told you |
| `player`, `table` | Look at an account or a group table; pause, close or delete one (`--yes`) |
| `takedown` | Properties their owners have asked us not to use |
| `retention` | Delete what the privacy policy says is deleted (the bot also does this hourly) |

Every command takes `--home <folder>` to use a different data folder.

## How a turn works

1. **Route.** Who is acting and at which table comes from the platform, never from a model.
2. **Commit.** A tapped choice already carries how it will be tested. A typed action gets one
   small "referee" call that commits the test before any die is rolled.
3. **Roll.** Code rolls, records the roll, and does the arithmetic.
4. **Narrate.** One "narrator" call writes the scene and the next choices, as JSON.
5. **Check.** The scene must fit the schema, repeat the outcome it was given, stay in length,
   leak nothing hidden and show no machinery. Small faults are repaired in code; a scene that
   cannot be used is tried once on a second model.
6. **Save, then show.** The roll, the new state and the reply are saved in one transaction,
   and delivery is safe to repeat after a crash.

A refusal ends the turn and is never sent to another model. An outage falls back to the next
model in the chain. The whole turn has one time budget, 20 seconds by default.

## How a table works

In a group chat the same engine runs a table of several players.

1. **Gather.** The first thing a group is told, when the game arrives or is let in, is how
   a table plays. Whoever picks the story hosts it. The others take a seat by tapping a
   hero's button, which reads "Join as" and the hero's name, and that tap is the one that
   confirms they are 18 or over. The host begins.
2. **Declare.** Each round every seated player makes one move: a tap on a choice, or a reply
   in their own words. A typed move gets its referee call at once, so its test is committed
   when it is declared. A move can be changed until the round closes. A choice somebody has
   taken says so on its button, with that hero's first name, and can still be taken: two
   heroes may try the same thing.
3. **Close.** The round closes when everyone present has moved, or when its window runs out:
   90 seconds, 15 minutes (the default) or a day after the round's first move. Whoever did not
   move hangs back and nothing happens to them. After two rounds away, a seat is no longer
   waited for until it moves again.
4. **Resolve once.** Every die is rolled and written down, then one narrator call writes one
   scene for everyone. However many succeed, an objective moves one step a round, so a
   table's story runs up to twelve rounds and usually about eight.

Only the host begins the story, sets its pace or rating, calls a round early, shelves the
story or deletes the table. A table plays at PG-13 at most. Anyone in the chat can tap Soften
to take the last beat off the page, and who tapped is not recorded. In a group the engine
handles only commands, button taps and replies to its own messages; anything else is dropped
before it is stored.

So whatever a table must answer in words is asked in a way the answer can come back: a
message with a reply box, which Telegram opens only for the people the message names, or for
whoever wrote the message it answers. The question therefore names who it is for, says to
reply to it, and is never sent as an answer to one of the game's own messages. A world of the
table's own was once asked for without any of the three, after a tap on the shelf: the box
opened for nobody, the description was typed as an ordinary message, and it never arrived.

## Where things live

```
config/      models.toml (which model plays which role), tiers.toml (every price and
             allowance), econ.toml (what the pricing assumes), example settings
prompts/     what the narrator, referee and planner are told
strings/     every line a player reads
worlds/      the starter worlds' public briefs (their hidden plans live in the data folder)
src/paracosm/
  core/      the engine: turns, queues, background jobs, starting stories
  game/      rules: dice, pacing, the story plan, the narrator and referee contracts
  llm/       model adapters, routing, the cost ledger
  billing/   the price list, grants, allowances, who gets what, orders and payments
  store/     SQLite: one main database, one folder per table
  telegram/  the Telegram front end
  safety/    the gate, limits, the hard-line classifier, the takedown list
  community/ the desk: what players tell the maker, and the answers
  admin/     the command line, backups, the doctor, health, retention, alarms
  tools/     fixtures, the starter-world planner, the bake-off, the drill
tests/       unit and integration tests on scripted models, plus recorded real answers
data/        created on first run; never committed
```

## What is built

- The game loop, fair dice, and one transaction per turn with crash recovery.
- Story structure: a plan with a goal, a clock, three chapters and endings chosen by tracked
  choices; short and full-length stories; a status line under every scene.
- Six original starter worlds, build-your-own from a description, "surprise me", and
  "continue this story".
- Claude through Anthropic's SDK and every other model through OpenRouter, with fallback on
  outages, per-plan routing, and a cost ledger with named budget lines.
- Group tables: seats, rounds that resolve once, three paces, host controls and Soften.
- Age confirmation on the first tap, the hard lines in code, fixed crisis and under-18
  answers, and the desk: feedback, reports, support and data deletion answered by a person.
- Limits that fail safe: a rate limit, a waitlist for new players, and alarms that pause free
  play on their own when a budget line runs out.
- Plans and payments (`docs/design/PRICING.md`): a price list in one file; allowances as the
  only limits; Telegram Stars subscriptions with renewals, failed renewals, cancellations,
  upgrades, downgrades and refunds; a daily check of the books against Telegram's own; and
  `econ`, which rebuilds the pricing tables. Offers and payments ship switched off.
- Pictures, clips and voice (`docs/design/MEDIA.md`): every starter world opens with its
  own picture, at no cost; plans get turn art that keeps the hero recognisable, a clip at
  an ending and scenes read aloud. Always behind the scene, never in its way.
- Listening (`docs/launch/COMMUNITY.md`): `/about`, a board with votes and a column for
  what was declined and why, `/news`, notes from the maker for those who ask for them,
  Founders, and `/me`. When something ships, everyone who asked or voted is told, once.
- What an ending leaves behind: a stamp in the player's `/passport` (which ending, of how
  many), one thing their hero kept, which the next story's hero carries, and a card with
  a start code that opens the same story for a friend. The card says nothing of how the
  story went, and a story built on someone else's property is never named on it.
- The shelf (`/saves`): every story begun in a chat is kept. A player comes back to one,
  branches it to try another way, takes a copy as a text file (what happened, how it
  stands, every roll), or deletes it. Dice that were cast and are waiting for their scene
  wait with their story, so neither putting a story aside nor branching it earns a second
  roll. A free player moves between one unfinished story at a time; the others are kept,
  closed, and never deleted.
- The illustrated chronicle (`docs/design/MEDIA.md`): a finished story retold by the top
  writer in three chapters, each with a picture, paid for by a plan's allowance or a
  credit, and only once the first chapter has arrived.
- Long stories (`docs/design/STORY-STRUCTURE.md`): a Feature of six chapters; an Epic of
  five arcs; a world without end, in seasons, where the player says what they are after
  or the world does. The last two are held back by a switch (`long_stories`) until the
  maker has read what a long story played on real models showed. Each arc is a story of its own with a real ending, and what carries
  between arcs is a handful of lines written by code, so the three-hundredth turn costs
  what the tenth did. Stories saved by three earlier versions are kept as tests and are
  played to their endings by this one.
- The Daily (`docs/launch/COMMUNITY.md`): a chapter a day that everyone plays alone, one go
  each, with how everyone's go ended and the majority's ending as where tomorrow opens.
  Chapters are drafted with `paracosm daily draft` and reach nobody until approved.
- Reminders: a player who asks is told, rarely and at most three times, that a story of
  theirs is waiting. Nobody else is ever written to first.
- The numbers (`docs/launch/METRICS.md`): `paracosm stats` for the funnel, speed, where
  players came from, money and spending, as counts only; `paracosm link <label>` for a
  start link for each place the game is posted; and a few lines to the maker each morning.
- The app's API (`docs/design/API.md`): a second front end over the same engine and the
  same queues, on the standard library alone. Sign-in by device or by Telegram's own
  signed data, turns fetched by an id the app makes (so a lost connection or a crash is
  answered by asking again), a feed, and a table view. It is off until a port is set, and
  listens on the machine only.
- The app (`docs/design/APP.md`, in `app/`): one Expo project. Its web build is the table
  view inside Telegram (a button under each scene in a private chat, a link in a group
  once the bot has a main Mini App), and the site: a front page that says where the game
  can be played, and the terms, privacy, content and support pages. Outside Telegram it
  is the whole game for one player, which is what the iPhone build will be. It ships
  closed to new installs without an invitation.
- A Telegram front end, tested against a stand-in Telegram, in process and over HTTP
  against the installed service. It has not yet been run against the real Telegram: that
  is the maker's first run of the one command above.
- Operations: backups that have been restored, `doctor`, a watchdog that runs on a second
  machine, retention, the takedown list, and the service files in `deploy/`.
- The drill. At 200 chats at once, a fifth of them group tables, with crashes in the
  middle of turns, model outages and Telegram timeouts injected, nothing was shown in the
  wrong chat, lost, doubled or left blank.

Not built yet: the iPhone build's purchases, sign-in and store kit, and what follows them
in `docs/`. Payments have been tested against a
stand-in Telegram only: the payment test (`paracosm paytest on`) puts every kind of
purchase and refund to the real one for 1 Star each, and comes before the switch is turned
on.
