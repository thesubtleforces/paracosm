# PARACOSM

*n. a richly detailed imaginary world.*

**Many endings. Find yours.**

```
> You stand at the edge of the ruined causeway. Below, the salt marsh
> exhales its evening fog. Something in the reeds is wearing a lantern
> the way an angler-fish wears its lure.
>
> The ferryman said three coins. You have two.

what do you do?
```

A story game with a Game Master. You say what your hero does, the dice have their say,
and you both find out what happens. Every story on the shelf has more than one ending,
and what you choose, and how your luck runs, decides which you find. It is played in
Telegram, alone or with the group chat you already have, and in an iPhone app. Take a
story from the shelf, or describe any world you can imagine.

**Where it stands (December 2026).** The game is built and tested, and not yet open to
the public. It has been tested against stand-ins for Telegram and on real models, and
has run on the maker's own machine, on the real Telegram, since 12 December. What is and
is not proven is listed under "Where it stands", further down.

## What it is

- **It begins a story before it explains itself.** The first thing anyone reads is two
  lines of one ("The ferryman said three coins. You have two."). Then the Game Master
  speaks, as itself: glad you came, wry, brief, and plain in its first breath about
  being an AI. Money, the law and safety are said plainly, by nobody in character.
  ([Where it stands in the market, who speaks where, and the look](docs/design/BRAND.md).)
- **One tap to start.** A stranger presses Start, confirms they are an adult, and is in
  the first scene. (In the app there is one question first: who they will be.) The first
  story takes about ten minutes and ends properly.
- **You always know what you are doing.** Every story has a goal, stakes and a clock, in
  view from the first scene to the last: `Chapter 2 of 3 · 1 of 3 bell clues · 2 days to
  the festival`.
- **The dice are fair, and you can check.** Difficulty is set before the die is rolled,
  the die is rolled by code and not by the storyteller, and `ROLLS` shows every roll of
  the story in order.
- **You know your chances before you choose.** Each choice says the chance that it works
  for your hero and what it risks. When the die lands it is told in plain words, and opens
  on what you tried: `🎲 Talk the guard round: needed 10, rolled 13. It works.` A near miss
  still works, at a cost.
- **Stories end, more than one way.** Three chapters, a finale, and one of two or three
  endings chosen by what you did. The line under an ending says how many the story has
  and how many of them you have found. Then a card to pass on, and "Continue this
  story".
- **Any world you can describe.** Your own idea, a mash-up, or something in the spirit of
  a film, show, book or game you love. The game tells a new story with its own plot and
  people. It does not copy anyone's.
- **A table in the chat you already have.** Add the bot to a group and it runs the
  table: seats, turns at the pace you choose (live, relaxed, or a move a day), and one
  resolution for everyone's move.
- **Pictures, and things to keep.** A picture for the moments that matter, a passport of
  the endings you have reached, and an illustrated chronicle of a finished story.
- **The Daily.** One five-minute chapter a day that everyone plays alone, then compares.
  What most players did is where tomorrow's chapter opens.
- **A map and a sheet, one tap from any scene.** The same game as a page: the quest log,
  every hero, and a map of the story's places that is lit as you reach them, inside
  Telegram. It is also the start of the iPhone app.

It is for adults. Stories are PG-13 unless a player asks for R in a private chat, and
never explicit. It is written by an AI and says so on the first screen.

Eight worlds ship with it, all original: a mountain town's silenced bell, a house that has
locked its doors, a ledger of every debt going under the hammer, twelve soldiers and one
bridge, a race across a glass desert, six lights on the sea floor, a door in a hedge that
opens on another world, and three nights to save an inn and know your own heart.

## Run it: one command

To run it as a private test bot that only you can play, on a Linux server or a Raspberry
Pi:

1. In Telegram, message @BotFather: `/newbot`, a name, a username. It replies with a
   token. Use a new bot, not one that is in use.
2. On the server, paste this one line:

   ```sh
   curl -fsSL https://raw.githubusercontent.com/thesubtleforces/paracosm/claude/practical-euler-fhbdi8/start.sh | bash
   ```

3. Paste the bot token and your OpenRouter key when it asks. Both are hidden as you paste.
4. When it says so, press Start on your bot in Telegram.

The game then runs as a service: you can close the window, and it comes back by itself
after a restart. Pasting the same line again later updates it and asks nothing. It costs
about $1.30 once, on your OpenRouter key, to write the eight starter stories, and roughly
ten cents a story to play. An update that changes how stories are planned writes them
again, for about $1.30 more, and says so as it does; a story someone is in the middle of
keeps the plan it began with. To see that it runs on your machine first, with no keys and
nothing installed, add ` -s -- --demo` to the end of the line.

### To look before anything is changed

There is a second script for that. It is the same setup, one step at a time. Without
`--apply` it only looks: it writes no file, installs nothing, and asks for no password
and no key.

```sh
curl -fsSL https://raw.githubusercontent.com/thesubtleforces/paracosm/claude/practical-euler-fhbdi8/private-test.sh | bash
```

It lists every step (Python, the network, the game's files and which version they are,
the two keys, the settings, the starter stories, the service, the short command), says
which are done, and says what it would do about the rest. Then

```sh
curl -fsSL https://raw.githubusercontent.com/thesubtleforces/paracosm/claude/practical-euler-fhbdi8/private-test.sh | bash -s -- --apply
```

does the steps that are left, and only those: run it a second time and it finds nothing to
do and changes nothing. It is written for Linux with systemd (Arch and Omarchy, Debian,
Ubuntu, Raspberry Pi OS, Fedora). So far it has been run from end to end on Ubuntu only,
against a stand-in for Telegram.

Afterwards one short command does everything else, with no flags or paths to remember:

| To | Run |
| --- | --- |
| See that it is running, what it has been doing, and why a turn failed | `paracosm status`, `paracosm logs` |
| See the launch, step by step, and what stands before the next step | `paracosm gates` |
| Let a friend in | `/invite` in your chat with the bot |
| Change a setting | `paracosm set <name> <value>` |
| Put the game's site at an address of your own | `paracosm site play.example.com` |
| Get a report that is safe to paste to whoever builds the game | `paracosm report` |
| Show whoever builds the game a story of yours that went wrong | `paracosm story pack`. The bot sends you one file to attach |

The launch, in order, with a command for every step: [`docs/launch/RUNBOOK.md`](docs/launch/RUNBOOK.md).

## What is in this repository

```
engine/           the game: rules, dice, story structure, limits, money, the API
                  (Python 3.11+, standard library only: nothing to install)
app/              the app: one Expo project for the web pages and the iPhone
site/             the app's web build as plain files, served by the engine itself
deploy/           the service files and the short `paracosm` command
start.sh          the one command
private-test.sh   the same, one step at a time: it looks first, and changes nothing
                  without --apply
docs/launch/      the runbook, incidents, takedown, the first fifty players, metrics
docs/legal/       terms, privacy, content policy, refunds: drafts for approval
docs/design/      how the engine, the stories, the prices, the media and the app work
docs/research/    what was read before building, with dates
hermes/, templates/, install.sh, IMPLEMENTATION.md
                  the classic edition (below)
```

## Where it stands

| | |
| --- | --- |
| Built | The game on Telegram, alone and in groups; story structure with goals, clocks and endings; real models with fallbacks; safety and limits in code; Stars payments (switched off); pictures, clips and voice; the board, the desk and Founders; the Daily, the passport and the chronicle; long campaigns; the app's API; the app's pages, served by the engine; a look of its own (each story's colours, five hand-made styles of picture, the faces of a story's heroes and of the people they meet, a drawn map of each story that is lit as its places are reached, and a story that opens and ends under its own picture); the iPhone app, with purchases through Apple (switched off), Sign in with Apple, notifications, and one command that builds it; the store kit for the App Store ([`docs/launch/IPHONE.md`](docs/launch/IPHONE.md)); a scene to step into where a story ends, a cutscene where a chapter closes, and a longer cutscene made at the video vendor (all switched off: [`docs/design/WALK.md`](docs/design/WALK.md)) |
| Checked | 2,184 engine tests; a drill of 200 chats, 50 phones and 140 links to a scene at once, with crashes and outages injected, and shown failing when isolation is broken on purpose; 328 tests of the app's screens; a real browser playing a story through the pages to its ending, opening them the way Telegram opens a Mini App, and stepping into a scene with two thumbs at once, from a phone's own browser and from the one inside Telegram, and tapping an act in a directed scene held by the model's own pause, which the browser records and the game reads back as a clip (249 checks); what the iPhone build will declare to Apple, held line by line |
| Proven on real services | The models (a bake-off across the roles), pictures, an illustrated chronicle, the Daily's first week (written twice), whole stories played to their endings through the app's pages on real models and real pictures (the App Store's eight screenshots are the latest of them), and at the video vendor, on the first model scenes ran on: a scene written from a real story, started, ended and booked to the second, the daily check of the game's books against the vendor's, and a 22-second cutscene. The faces of the people in the starter stories: the plan writer gave each of 23 people a look, they were drawn from those, four stories were played through the pages until their heroes met them, and two more to their endings, the first of which showed three faults in how people are met and told of (mended, and not seen in the second). Every scene model the vendor offers was then run and compared ([`docs/research/2026-12-15-scene-models.md`](docs/research/2026-12-15-scene-models.md)). The six starter stories' maps were drawn from their plans (23 December), and each of the thirty-four places was drawn where its plan put it |
| Run on the maker's own machine | The game on the real Telegram, as a service; an update in place; the site at an address of its own through one Cloudflare tunnel; the video vendor's key taken (12 to 15 December 2026) |
| Not yet proven | A Raspberry Pi, real Stars, and a scene on the model scenes now run on. On the maker's phone the first model's scenes loaded and could not be played, so scenes were moved to a world model the maker chose by playing each one. Nothing of that model has been run for real: the network this was built on carries no live video. Also everything about a real phone: Apple, the build service, the purchase provider, a notification, a purchase |
| Not built yet | A check that an app install is one real device; a scene at a group's table; a scene at a story's last decision in the drill (the scene itself is built and switched off, and nobody has yet seen one play: [the design](docs/design/WALK.md)); the longer cutscene in the app; Android. Kept for after launch: a hero a player describes for a story from the shelf, and an emblem for each player ([the list](docs/launch/COMMUNITY.md)) |

Nothing is sold, offered or posted until its switch is turned, and every switch ships
off.

## The classic edition

Paracosm began as a persona and nine skills for
[NousResearch Hermes Agent](https://github.com/nousresearch/hermes-agent): no server code
of its own, only markdown, a few small scripts and a good model, for a private table of
friends. It still works as it always has, and it is no longer developed: the engine above
replaces it for anything public, because a pack of instructions to a model is not a
boundary a stranger cannot argue with. Its files are untouched, and
[IMPLEMENTATION.md](IMPLEMENTATION.md) is still its setup guide.

It has the feel of the classics: a parser's `>` prompt, a basement tabletop, a multi-user
dungeon at two in the morning.

### What it does

- **⚡ Playing in two messages** — `/new-game` deals three illustrated table cards
  (distinct genres, ready-made characters) plus "describe your own scenario." Pick one and
  the next reply IS Scene 1 — under a minute from cold start. The world deepens
  progressively as you play, not in a big upfront build. Want the full Session Zero
  ceremony (interview or dice-rolled Roulette, every dial)? `/new-game deep`.
- **🎯 Always a next move** — every scene is tight (1–2 paragraphs, TV-episode pacing) and
  ends with a numbered choice block: reply `2`, type `GO NORTH`, or say anything at all —
  the menu is a courtesy, never a cage.
- **🎲 Real gameplay** — d20 + stats vs DC, rolled by an actual RNG and shown in the open.
  Combat, skill checks, inventory, economy. Puzzles whose solutions are pre-committed
  before you ever see them (no "the GM made it up when you guessed").
- **🎨 Illustrated at pace** — art most turns via fal.ai FLUX (fast tier for turn art,
  quality tier for the big moments), with a locked per-campaign style bible so turn 40
  looks like turn 1. Three cinematic video cutscenes per campaign: title, set piece,
  ending.
- **💾 Real saves** — every campaign is a folder of readable files: world bible, character
  sheet, append-only journal, GM secrets. List, load, **branch into what-if timelines**,
  export as a zip.
- **📼 Emulation mode** — `/emulate <URL or title>` turns any media property into a
  playable, canon-adjacent campaign in that world's rules, tone, and look.
- **👥 Party mode** — drop the bot in a group chat: everyone gets a sheet, initiative
  order in fights, spotlight rotation, `/vote`, and private DM side-scenes for the rogue
  who slips away.
- **🌒 A living world** — opt in and the world moves while you're away: faction clocks
  advance on a daily cron, and sometimes a raven finds you — an unprompted, in-fiction
  message. Quiet worlds nudge gently; they never spam.
- **📖 The chronicle** — `/chronicle` binds your journal into an illustrated recap:
  chapters, best rolls, body count, the cast, the ending.

And it is *only* a Game Master. Ask it to write code and you'll meet the Fourth Wall — an
unwinnable meta-mystery with escalating flavor text. (Your actual answer is one polite
sentence: it only runs games.)

### Its files

```
hermes/SOUL.md            the Game Master persona & ethics
hermes/AGENTS.md          operating protocol: turn contract, media budget, guardrails
hermes/skills/            nine skills: new-game, game-master (+ dice/combat/puzzle/
                          fourth-wall references), saves, emulate, scene-art, cutscene,
                          party-mode, world-tick, chronicle
templates/campaign/       the save-file schema every campaign is born from
install.sh / install.ps1  idempotent installers (--dry-run supported)
IMPLEMENTATION.md         the full setup guide: Pi / VPS / macOS / Windows
```

### Installing it

```bash
git clone https://github.com/thesubtleforces/paracosm
cd paracosm && ./install.sh
```

Prereqs: a working Hermes Agent install with a Telegram bot connected, and (optionally) a
`FAL_KEY` for images/video. **[IMPLEMENTATION.md](IMPLEMENTATION.md)** walks the whole
path — box provisioning to test checklist — in ~30 minutes.

## Licence, and worlds inspired by other works

No licence has been chosen for this repository yet. What remains of Expo's template in
`app/` is covered by `app/THIRD-PARTY-NOTICES.md`.

A player may ask for a world in the spirit of something they love. The game riffs on
tone and rules and never reproduces anyone's text, scenes or characters; nothing the game
itself ships, sells or shows in public uses another work; and a work whose owner objects
is blocked ([`docs/launch/TAKEDOWN.md`](docs/launch/TAKEDOWN.md)).
