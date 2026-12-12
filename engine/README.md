# Paracosm engine

The game itself: a small Python service that owns the rules, the dice, the story structure,
the limits and the cost log. A model is asked for one thing only, a scene as structured
data, and everything it returns is checked before a player sees it.

This is a work in progress toward the public launch. What works today is listed under
"What is built"; the rest of the plan is in `docs/launch/` as it lands.

## Try it

Python 3.11 or newer. From this folder:

```bash
pip install -e ".[dev]"

# A whole story on scripted stand-in models: no network, no key, nothing spent.
python -m paracosm play --fake-llm

# The test suite, the linter and the type checker.
python -m pytest -q && ruff check . && mypy
```

To play with real models you need two things: a key, and the hidden plans of the starter
worlds, which are written once per deployment and are never kept in the repository.

```bash
export OPENROUTER_API_KEY=...          # every model can be reached this way
export ANTHROPIC_API_KEY=...           # optional: Claude models are then called directly

python -m paracosm models --ping       # which route each model takes, and whether it answers
python -m paracosm worlds build        # writes the six hidden plans (about $0.70, once)
python -m paracosm play                # pick a world, or build your own from one sentence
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
| `bakeoff` | Give every candidate model the same work and compare them; `--quick` is the nightly check of the model in use; `--dry-run` costs nothing |
| `budget` | Spending against each budget line; `budget export <file.csv>` for the books |
| `fixtures` | Record real answers from real services for the tests |
| `allow`, `switch` | Who may play while the doors are closed; the launch switches |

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

## Where things live

```
config/      models.toml (which model plays which role), bakeoff.toml, example settings
prompts/     what the narrator, referee and planner are told
strings/     every line a player reads
worlds/      the starter worlds' public briefs (their hidden plans live in the data folder)
src/paracosm/
  core/      the engine: turns, queues, background jobs, starting stories
  game/      rules: dice, pacing, the story plan, the narrator and referee contracts
  llm/       model adapters, routing, the cost ledger
  store/     SQLite: one main database, one folder per table
  telegram/  the Telegram front end
  tools/     fixtures, the starter-world planner, the bake-off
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
- A Telegram front end, tested against a fake Telegram. It has not yet been run against the
  real service from this repository: that needs a bot token.

Not built yet: age confirmation and the safety layer, group tables, payments, pictures and
sound, the app. They are the next milestones.
