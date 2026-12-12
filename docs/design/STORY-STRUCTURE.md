# Story structure: lengths, sagas, and what carries between arcs

Every story has a goal the player can see, chapters with objectives code can check, a clock,
and an ending chosen from tracked choices. This note covers how long a story is, and how
the long forms keep that promise.

## Lengths

A length is a list of chapter turn limits (`FORM_LIMITS` in
`engine/src/paracosm/game/planner.py`). Code closes a chapter at its limit, so a story ends
inside its budget whatever the model does.

| Length | Chapters and turns | For whom | Begun how |
| --- | --- | --- | --- |
| Short | 3 chapters: 3, 4, 3 (10 turns) | Everyone | Any starter world; a Visitor's own world |
| Full | 3 chapters: 7, 9, 8 (24 turns) | Plans | A starter world on a plan; chosen when building |
| Table | 3 chapters: 4, 4, 4 rounds | Tables | A story begun in a group chat |
| Daily | 1 chapter of 5 turns | Everyone | `/daily` |
| Feature | 6 chapters: 6, 7, 7, 7, 8, 7 (42 turns) | Resident and up | Chosen when building |
| Epic | Five arcs, each 3 chapters: 5, 6, 5 | Worldbuilder and up | Chosen when building |
| Without end | Seasons, each 3 chapters: 5, 6, 5 | Worldbuilder and up | Chosen when building |

A player whose plan has more than one length is asked which, once, when they build a world
(`forms` in `engine/config/tiers.toml`). A Visitor is not asked.

## Sagas: stories made of stories

An Epic and a world without end are both a **saga**: a chain of ordinary stories, each with
its own plan, its own chapters and its own ending. What differs is what happens when an arc
ends.

- **An Epic** has five arcs under one aim, taken from the first arc's stakes. At the end of
  arcs one to four the ending reads "Arc 2 of 5 ends: …" and its button is "On to Arc 3 of
  5". The fifth arc is told it is the last and must bring the whole saga to its end.
- **A world without end** has seasons and no last one. At a season's end the player taps
  to let the world decide what comes next, or says in a sentence what they are after. Their
  words reach the planner inside the game's own frame, and are held to the same lines as
  any world a player describes.

The next arc is built the way "continue this story" always was: the same hero, rested and
carrying what they carried, and a new opening and plan from the planner. The planner is
told where the arc sits and how the earlier arcs ended:

```
WHERE THIS STORY SITS
This story is arc 2 of 5 of a saga called The Drowned Light.
What the whole saga is about: The wreckers of the cove mean to own this coast, light by light.
Give this arc a goal of its own that can be reached in about fifteen turns and is a real step
in the saga. It ends with its own finale; the saga does not.
What has happened so far, oldest first (this story begins after the last):
- Arc 1, The Drowned Light: A Light and a Second Chance. The ship is saved and Brine stands
  his watch again, a changed man.
```

That frame is written by code and stands apart from the player's description, which is
only ever a description.

### What carries, and why it stays small

`Saga` (in the story's state): its kind, its name, its aim, which arc this is, how many
there are, a line for each earlier arc, and for a world without end the others at work in
it. Nothing else crosses from one arc to the next.

- **A line an arc.** When an arc ends, code writes one line from its title, the ending
  reached and that ending's sketch. No model summarises anything.
- **Never more than six lines of 280 characters.** Past that the two oldest are folded into
  one. So what the planner and narrator are told about the past is the same size at season
  twenty as at season three.
- **The goal is always in view.** Every scene's status line begins with where it stands
  ("Arc 2 of 5 · Chapter 1 of 3 · …"), and the quest message carries the saga's aim under
  the arc's own goal.

A test plays a world without end for 300 turns on scripted models and checks that every
season ends inside its turns, that a goal is shown throughout, and that the narrator is
sent no more late on than a fixed allowance over the start.

### Others at work in a world without end

When a world without end begins, the planner is asked once, behind the first scene, for
three groups who want something (`engine/prompts/factions.md`). Code keeps a clock for
each. Between seasons every clock moves one step, except for a group the season was spent
against (its name is in the season's title, goal or the player's words), which is set
back. When a clock fills, the next season's planner is told that group has got what it was
after, and its clock starts again. The player is never shown the clocks: they are in the
narrator's standing notes with the instruction to let them be felt.

### When a plan lapses

The arc in hand is always finished: nothing stops a story already begun. The next arc
opens only on a plan that has that length. Until then the saga waits on the shelf, and
picks up from the same place when a plan returns.

## Stories saved by older versions

A story's state is plain JSON. A field added later has a default, and a field this version
does not know is ignored, so a story saved by an older version loads as it was.
`engine/tests/fixtures/saves/` holds stories saved half-way by the engine as it stood at
three earlier points (story structure, payments, listening), alone and at a table. A test
puts each on a table of the current version and plays it to its ending. Every later
change to the state has to keep those passing.

## What trying it for real showed

One Epic arc change and one set of factions were asked of the real models on 12 Dec.

- The first try told the opening where the arc sat but not how the last arc ended, and
  the model invented an ending that contradicted it. The frame now carries the earlier
  arcs' lines, and the second try opened from the ending that was actually reached.
- A planner on the cheaper chain titled its chapters "Chapter Two: The Whelping Shoal".
  The game numbers chapters itself, so a number in front of a title is now removed.
- The factions came back usable on the first try once the prompt asked for "to …".

## Not built

- **A sequel at a table.** "Continue this story" and the long forms are for a player's
  own chat. A table's story ends, and the table tells another.
- **Choosing a long form for a starter world.** The six starter worlds have plans of
  three chapters. A Feature, an Epic or a world without end begins from a world the
  player describes.
- **Re-measuring the full-length story.** Twenty-four turns was set to come out at about
  thirty minutes. Real play has to say whether it does.
