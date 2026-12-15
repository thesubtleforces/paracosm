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

## How a story is paced

The turn limits above are the most a chapter can take. Inside them, code keeps a story
moving and makes sure its ending is the player's own (`engine/src/paracosm/game/pacing.py`).
Each rule here came from playing all six starter stories through on real models on
14 December; what was seen is under "What trying it for real showed".

- **Time presses, and never ends a story in the middle.** Time lost shows on the clock,
  but the last unit of it is kept for the last chapter (`mechanics.tick_clock`).
- **Nothing gained for two turns, and the world acts.** It pushes (a chapter's planned
  push happens once), and the first choice toward an objective in that scene simply works:
  no die (`pacing.hand_over_lead`). Three turns for a player who has finished a story.
- **A chapter's turning point has room.** The scene that closes one chapter and opens the
  next may run to about 130 words, where an ordinary scene is 60 to 90.
- **The finale is a scene of its own.** When the last chapter's objectives are done, the
  story's last decision is staged before anything ends: who is there, what each wants,
  what hangs on it. The narrator writes it in two named parts, the result of the last
  action and then the moment itself. The tracked choices are offered there and only there
  for certain, each as a decision and not a test, beside a way to refuse. There are never
  more than four buttons, and what the story needs comes first: every decision, then a way
  to refuse, and only then anything else the narrator offered (`narrator.finale_choices`).
- **Each decision is the player's.** A story's two tracked choices are often two separate
  decisions. When the player takes one and the other could still change the ending
  (`pacing.live_flags`), the finale goes on for a scene that puts it. A choice that can no
  longer change anything is not asked.
- **What is not an answer does not end the story.** A question at the finale is answered,
  and the decision stands. Words typed there that settle nothing get the decision put once
  more. A tap, the way of refusing included, is an answer. At a table the same holds for a
  round in which everyone who moved typed.
- **So a story runs a few turns past its chapters:** a scene for each decision, and at
  most one more (`pacing.finale_room`). A test plays hundreds of random players and holds
  every story to that, and the nightly check and the bake-off allow the same.
- **The ending is told what the finale was.** Whether it put a choice, and whether the
  hero took it, turned it down, or did something else there. An ending is never told the
  hero refused a choice that was not offered.
- **People stay who they were.** The narrator lists who a scene introduces, and someone
  is met when the scene the player reads names them: a name that is only listed has been
  shown to nobody. The story keeps up to fourteen (`CampaignState.people`) and tells the
  narrator at every turn who has been met and how they were described. When there is one
  too many, the earliest met goes, but never one of the plan's own people. The plan lists
  the two to five people who matter, and what each wants is in the narrator's standing
  notes for the whole story.
- **Nobody is named on a button before they are met.** The button says who they are
  ("Offer the company's captain a share"), and a finale is told whom to name. A word
  spelled like a name is not always the name, so a button is read warily
  (`narrator.namings`): its first word is its verb ("Mark the door"), and a name beside
  another capitalised word is somewhere else ("Karrow Ford", "Fort Karrow"). Where it is
  not sure, the button is left as written: a name that slips through is a small fault, and
  a button rewritten around a word that was no name is a broken one.
- **Nothing shown gives the plan away.** A chapter's label and lead are on screen the
  moment it opens, so the plan writer is told to word them as the hero would on setting
  out, never as what they will turn out to prove.

### Plans written for an older version

The starter stories' plans are written on each installation, by a model, and kept out of
the repository. When the game asks something new of a plan, `PLAN_VERSION`
(`engine/src/paracosm/game/worlds.py`) is raised, and an update writes the starter plans
again: about $1 with the top writer, about a cent with `--cheap`. An older plan still
plays, and a story already begun keeps the copy it began with. `paracosm doctor` and
`paracosm worlds` say when a plan is old, and `paracosm worlds build --stale` writes only
those again.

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

### Six starter stories played through (14 Dec)

After two notes from the owner's own play ("the stories do not feel fleshed out"), all six
starter stories were played through on real models as a pilot player gets them: full
length, the premium narrator, the top writer's ending. A scripted player mostly followed
the story's leads, sometimes wandered and sometimes typed. Then the game was changed and
they were played again, five rounds in all.

| Seen before | After |
| --- | --- |
| A last chapter of one scene, twice: time lost to failed rolls had ended the story | No chapter under three scenes in the last round |
| Six to nine turns running with nothing gained, in four stories of six | Five at most, and that with the player wandering off the lead it was handed |
| The story's heart told in the ending and never played | Every story's finale staged, with each person in it saying what they want |
| A final choice offered scenes early, and an ending that contradicted what was played | Offered at the finale only. Each of two decisions put in its own scene |
| An ending that decided for the player: grain given to the enemy, and so a man hanged | A way to refuse beside every decision |
| People named before they were met; a mayor with three names | One name and one description each, held from scene to scene |
| A label that told the twist as its chapter opened | Labels that name what the hero is looking at |
| One scene in five cut before its last sentence; a finale cut inside a line of speech | Cut points moved well above what is asked for; a cut closes any speech it leaves open |
| "The flourish is small and beautiful": the engine's words in the story | The outcome is told in words not worth lifting |

| Story | Turns before | Scenes a chapter before | Turns after | Scenes a chapter after |
| --- | --- | --- | --- | --- |
| The Glass Ledger | 18 | 3, 7, 8 | 14 | 5, 5, 4 |
| The Bridge at Karrow Ford | 15 | 3, 9, 3 | 19 | 7, 7, 5 |
| The Road to Saffron Gate | 15 | 3, 9, 3 | 17 | 3, 6, 8 |
| The Silent Bell | 12 | 7, 4, 1 | 18 | 3, 7, 8 |
| Six Lights Below | 10 | 7, 2, 1 | 17 | 5, 3, 9 |
| The House at Wither Hollow | 12 | 3, 3, 6 | 15 | 5, 3, 7 |

What it did not settle:

- **About half of all rolls still fail** (45 of 82 before, 39 of 76 after). What changed
  is which: 35 of the first round's rolls were hard or heroic tests, and 4 of the last
  round's. The rest is the dice scale itself, carried over from the classic edition: an
  ordinary task is 11 on a d20, so a hero's best skill succeeds six times in ten and an
  average one five. Lowering each step by two would make an ordinary task succeed about
  two times in three. That is the owner's rule to change.
- **These are six plans, and every installation writes its own.** What was tested is the
  way plans are written and played, on one set of them. One of the six had a label that
  hinted at its chapter's reveal; the rule was tightened and that plan written again.
- **A scripted player is not a person.** It does not get bored, confused or curious.
- **The premium narrator would not write a finale of the length asked** five times in
  eight, however it was asked in one field. Asked for the finale's second part by name, it
  wrote it every time.
- **A free player's story was played twice, not six times:** two short stories on the
  everyday narrator, 11 and 12 turns, with both decisions put and no scene turned down.
  They cost under half a cent each.
- A full-length story came out at 14 to 19 turns, not 24: the limits are the most a
  chapter may take, and a player who follows the leads closes chapters sooner.

### A second reader's ten findings (15 Dec)

The change above was read cold by a second reviewer, who ran what it found. All ten held.
Each is fixed, and each fix has a test that fails without it.

| Found | Now |
| --- | --- |
| At a table, typed words that answered nothing ended the story at its finale | A round in which everyone typed is typed words: the decision is put once more |
| The nightly check and the bake-off failed any story that ran past its chapters' turns, which a finale does by design | Both allow what the finale may add, from the one place that says how much |
| An ending was told "the hero took none of the choices offered" when the finale had offered none | The game notes whether the finale put a choice. Two fixed test scenes that could not happen in play were rebuilt as ones that can |
| With a Mark Dunn in the plan, "Mark the door with chalk" became "The smith's son the door with chalk"; "Ride for Karrow Ford" became "Ride for the ferryman's widow Ford"; a scene that mentioned only the ford let the widow's name onto a button; a name first said inside single quote marks did not count | A label's first word is its verb. A name beside another capitalised word is another name. A name inside speech is a name |
| A cut scene could gain a quote mark nobody had left open: after `his 'old girl'`, `'im`, `'tween`, `6" of rope` | Marks are paired as they are read. A mark is added only where it is certain someone was speaking |
| A backslash in a person's role stopped the turn with an error no retry could clear | The role is put in as the plan wrote it |
| A narrator that marked one decision on three buttons pushed the other decision off them | Every decision, then a way to refuse, then anything else |
| Someone counted as met when the narrator listed them without naming them in the scene; the fifteenth person met pushed out the first, even one of the plan's own | Met when the scene names them. The plan's people are never forgotten |
| What each person wants was asked of every plan, stored and never read | It is in the narrator's standing notes |
| A test said room was made "without losing the goal", and passed only because of where the goal choice stood | It says what it shows |

What the fixes trade away, on purpose:

- **A stranger's name can still reach a button** where the words do not show whose it is:
  a label written with a capital on every word, or one that says "Ask Widow Karrow". It
  is left as written.
- **In a scene's prose, "past Mount Varga" still counts as naming Varga.** There a
  capitalised word before a name is as often what the person is called ("Keeper Brine"),
  and that is how a scene introduces them. Only a button is read the stricter way.
- **A cut line of speech that opens on a small letter is left open** (`she went on, 'the
  lamp died.`). A single mark before a small letter is far more often a dropped letter.
- **A role is shown as the plan wrote it,** a stray backslash included. Nothing breaks.

### Sagas (12 Dec)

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
- **Timing the full-length story with a person.** Twenty-four turns was set to come out at
  about thirty minutes. A scripted player finished in 14 to 19 turns; how long a person
  takes over them is still to be seen.
- **The people of a story in the app.** The game keeps who the player has met. The app's
  table view does not show them yet.
