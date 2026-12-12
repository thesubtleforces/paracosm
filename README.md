# PARACOSM

*n. — a richly detailed imaginary world.*

## Try the new engine: one command

Paracosm is being rebuilt as an engine of its own for a public launch (`engine/`). To run
it as a private test bot that only you can play, on a Linux server or a Raspberry Pi:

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
about $1 once, on your OpenRouter key, to write the six starter stories, and roughly ten
cents a story to play. To see that it runs on your machine first, with no keys and nothing
installed, add ` -s -- --demo` to the end of the line. More in
[`engine/README.md`](engine/README.md) and [`deploy/README.md`](deploy/README.md).

Everything below describes the classic edition: the persona and skill pack for Hermes
Agent, which still works as it always has.

A text-adventure Game Master that lives in your Telegram. Modern AI wearing the skin of
the classics — Zork's `>` prompt, the basement D&D table, the MUD at 2am — with real dice,
real consequences, illustrated scenes, and worlds generated the moment you ask for them.

Built as a persona + skill pack for [NousResearch Hermes Agent](https://github.com/nousresearch/hermes-agent).
No app, no server code of its own: markdown, a few small scripts, and a good brain.

```
> You stand at the edge of the ruined causeway. Below, the salt marsh
> exhales its evening fog. Something in the reeds is wearing a lantern
> the way a angler-fish wears its lure.
>
> The ferryman said three coins. You have two.

what do you do?
```

## What it does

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

## Repo tour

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

## Quick start

```bash
git clone https://github.com/thesubtleforces/paracosm
cd paracosm && ./install.sh
```

Prereqs: a working Hermes Agent install with a Telegram bot connected, and (optionally) a
`FAL_KEY` for images/video. **[IMPLEMENTATION.md](IMPLEMENTATION.md)** walks the whole
path — box provisioning to test checklist — in ~30 minutes.

## License & the emulation note

Personal-use project. Emulation mode is homage at a private table: it riffs on worlds,
never reproduces copyrighted text.
