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
| Epic | Five arcs, each 3 chapters: 5, 6, 5 | Worldbuilder and up, once `long_stories` is turned | Chosen when building |
| Without end | Seasons, each 3 chapters: 5, 6, 5 | Worldbuilder and up, once `long_stories` is turned | Chosen when building |

A player whose plan has more than one length is asked which, once, when they build a world
(`forms` in `engine/config/tiers.toml`). A Visitor is not asked.

**The two long kinds are held back by a switch** (`long_stories`, off; 23 Dec). While it is
off nobody is offered an Epic or a world without end, whatever their plan, and a button for
one kept from before asks again. A saga already begun goes on by its plan alone: nobody is
cut off in the middle of one. The launch's ninth step (`paracosm gates long`) says what
stands before the switch: that one long story has been played on real models and read for
what it forgot. See "A long story on real models", below.

A length tapped is held to what its player is offered at that moment. Before 23 Dec a
button's length was taken at its word, so a made-up button could ask a Resident's plan for
an Epic.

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
- **One choice is put early, and lived with.** Of a plan's two tracked choices, one is put
  where an earlier chapter closes (`FlagSpec.chapter`), in a scene staged as the finale is:
  two named parts, the decision on a button, a way to refuse beside it. The chapter stays
  open for the one turn that answers it, and then turns on the answer. From that scene to
  the last, the narrator is told what was chosen and what the plan says it changed
  (`narrator.decided_lines`). Taken or turned down, it is closed: no scene offers it
  again, a typed move cannot take it, and the finale puts only the other. A plan written
  before 21 December has no such choice and plays as it did.
- **Each decision is the player's.** Where a finale has two tracked choices to put (a
  plan of the older kind, or one whose early choice the clock swept past), they are two
  separate decisions. When the player takes one and the other could still change the
  ending (`pacing.live_flags`), the finale goes on for a scene that puts it. A choice
  that can no longer change anything is not asked.
- **What is not an answer does not end the story.** A question at the finale is answered,
  and the decision stands. Words typed there that settle nothing get the decision put once
  more. A tap, the way of refusing included, is an answer. At a table the same holds for a
  round in which everyone who moved typed. All of it holds for a choice put early, too.
- **So a story runs a few turns past its chapters:** a scene for each decision the finale
  puts, and at most one more; and the same two for a choice put early
  (`pacing.finale_room`). A test plays hundreds of random players and holds every story to
  that, and the nightly check and the bake-off allow the same.
- **A scene says which of the story's places it is in.** A plan lists four to six places
  with where each lies (`Spine.places`), and the narrator heads a scene in one of them
  with its name. The story keeps which it has been to and which it is in
  (`game/places.py`). That is what its map is drawn from, and lit by
  (`docs/design/MEDIA.md`, "A story's map").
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
those again. It was raised to 2 on 14 Dec (a plan lists its people, and more), to 3 on
16 Dec (a plan says how each of them looks) and to 4 on 21 Dec (one of a plan's two choices
is put early, with what it changes; and a plan lists the story's places).

## The dice

One twenty-sided die, plus the hero's skill, against a fixed scale: an easy task is 8, an
ordinary one 11, a hard one 14, heroic 17, legendary 20. A natural 20 always works and a
natural 1 never does. That much is the classic edition's and is unchanged.

**A near miss works, at a cost.** A roll that falls short by three or less
(`models.NEAR_MISS`) still works: the story moves on as it does on any success, and what
the choice risked (harm, time, trouble) is paid all the same. In a fight it is a blow
landed and a blow taken. Where nothing was at risk it works with nothing to pay. Short by
four to seven is a plain failure. Short by eight or more, or a natural 1, is a bad one,
and brings a new problem with it.

Why this and not easier numbers. On the scale alone an ordinary task was close to an even
chance, and 46 real rolls in 100 failed. Making every step three easier would also have
brought failure under a third, but by taking costs away: the clock and wounds would have
lost their bite. With a near miss the cost lands about as often as it did, and the story
moves on more.

| The chance that a choice works | Best skill (+2) | Average (0) | Weak (-1) |
| --- | --- | --- | --- |
| Ordinary task | 75% | 65% | 60% |
| Hard task | 60% | 50% | 45% |

One thing is not softened: with death switched on, the last-chance roll of a hero who is
struck down saves them only if it is made on its mark.

**What a player is shown** (`game/mechanics.py`, `game/verbs.py`, `telegram/render.py`):

- **Before a tap, each choice says the chance that it works,** worked out from the hero's
  own sheet by the same code that will roll it (`mechanics.choice_chance`): their skill,
  a threat's defence in a fight, the worse of two dice when they are wounded. A choice
  that is not rolled for shows no number.
- **In a chat the choices are written out in the message,** whole, each with its chance,
  and their buttons are one row under it with a number and a sign on each (`2 🧠`). A
  Telegram button is one line that cannot wrap, and a phone shows about forty characters
  of it: of 872 choices narrators really wrote, 7% lost words there and 35% lost words or
  the chance. In the message they wrap, whatever size of text the reader has set. They come
  last in it, right over their buttons; a hint comes before them. A choice may run to 100
  characters, where the game itself used to cut it at 60. (Until 2 January 2027
  the words were on the buttons. A phone of the maker's own showed "Thread the standing
  glass, the sho…".) The app's buttons wrap, and carry their words as they always did.
- **What the choices risk.** In a chat, one line under the choices. It names each by the
  number on its button and says what it would cost: "If it goes wrong: choice 2
  gets you hurt · choice 3 costs you time". (Until 21 December it read "At risk: 2 harm
  · 3 time", and in the private test "2 time" was taken for an amount.) In the app, on
  each button ("Climb to the bell chamber · 45% · risks harm").
- **When the dice land, one line: what was tried, one number against one threshold, and
  what came of it.** `🎲 Talk the guard round: needed 10, rolled 13. It works.` "Needed"
  is what the die itself had to show for a clean success, the hero's skill already
  counted in. A near miss reads `Close: it works, at a cost.` At a table the hero is
  named first: `🎲 Greta, talk the guard round: needed 10, rolled 13. It works.` What was
  tried is the label of the choice that was tapped, or a typed move as the referee
  restated it, which it is asked to do the way a button would read (`mechanics.tried`
  tidies one that comes back as "Tries to …"). In the app the same roll is drawn as a
  bar of the die's twenty faces, with the one it landed on standing taller, under what
  was tried and over the numbers and the outcome.

  The line named the strength and the chance until 21 December (`🎲 Wits · 75% chance ·
  rolled 16, needed 9 · it works, cleanly`). In the private test nobody who had not sat
  at a tabletop knew what Presence was, what 70% was the chance of, or what it was that
  had worked. Four ways of saying it were drawn from how other story games show a roll
  (what was tried first; the same with the strength and chance kept; the outcome first;
  the odds as a word in place of a percentage), and the maker chose the first. The
  chance is still on each choice before the tap, and the roll log keeps everything.
- **The first roll of a first story explains itself, once.** So does the first typed
  move that is done with no roll: "No dice for that one. I only roll when something is
  at risk." A tester who typed three moves and saw no dice asked whether the game had
  forgotten them. A question, and something that cannot be done, are not moves and get
  no such line.
- **A strength is said with what it is.** The five are Might, Agility, Wits, Presence
  and Spirit, and nobody should have to have sat at a tabletop to know what Presence
  tests. Each has a few plain words (`[stats]` in the catalogue: "winning people over"),
  said wherever a strength is first named: in the line of Scene 1 that says who the
  player is ("Best at Wits: sharp eyes, quick thinking"), where a hero is chosen, in a
  chat and in the app, and on the sheet, which gives each strength a line of its own
  with what comes most easily first.
- **At a table** a choice is shared and every hero's chance differs, so choices carry no
  number: each player is told their own when they move, in the line only they see.
- **A player who hides the dice** (`ooc: hide dice`) is shown no numbers at all.
- **ROLLS keeps everything,** in the same words and then in full: what was tried, the
  strength tested and the difficulty by name, who set it and when, the chance, every die,
  the skill's bonus and the sum.
- **An ending says how the dice went:** "17 turns · 10 of 14 rolls went your way",
  counted from the roll log, so it is right for a story begun on an older version too.

## How a scene's words are set

The private test called a scene "a wall of text", and its readers had to work out who
people were and what a named place was. Three things changed on 21 December, chosen by the
maker from drawings of a scene as it was and as it could be
(`game/text.py`, `game/pacing.py`, `telegram/render.py`, and `src/lib/prose.ts` in the app).

- **The place, over the scene, when the story has come to it.** `📍 The lamp room` in a
  chat, in bold, standing on the scene as a heading does; small capitals in the app. It
  is said at the opening and at every move to somewhere new, and not while the story
  stays (`pacing.remember_place` returns the place only when it has changed; "The lamp
  room" and "the lamp room." are one place). The narrator is told to keep a place's
  words the same from scene to scene. Where a story opens is the first place it has been.
- **Short paragraphs.** The narrator is asked for two or three, with a line said aloud
  beginning its own, and is told to put a blank line between them inside its text. Asked
  for real on 21 December, one narrator of the three in use did so and two sent one block
  whatever they were asked. So a block is set by the game (`text.paragraphed`): a line
  said aloud begins a paragraph, the telling after it begins another, and a paragraph
  still over seventy words is broken where a sentence ends nearest its middle. What
  arrives in paragraphs keeps them. Never more than five. Not a word is changed, only
  where the lines break; a story's opening, written once as one block, is set the same
  way. After both changes the same two narrators' eleven fixed scenes came out in two to
  four paragraphs, all usable.
- **Who someone is, where they are first named.** The narrator is told to say it in the
  same sentence ("Aldous Brine, the keeper of the light"), never to leave a tie between
  two people to be worked out, and to say what a place with a name of its own is the
  first time it is named. And the name is set heavier where the scene first says it: bold
  in a chat, a medium weight in the app. The game finds the words (`text.first_namings`:
  the full name, or the part of it that is a name by itself, never a title or "Old") and
  tells the app which they are, so both show the same.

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
there are, a line for each earlier arc, its people, and for a world without end the others
at work in it. Nothing else crosses from one arc to the next.

- **A line an arc.** When an arc ends, code writes one line from its title, the ending
  reached, that ending's sketch and how its last scene left things, in that scene's own
  words. No model summarises anything.
- **Never more than six lines of 400 characters.** Past that the two oldest are folded into
  one. So what the planner and narrator are told about the past is the same size at season
  twenty as at season three.
- **Its people, never more than six** (23 Dec): those the arcs have met, newest first, each
  with their name, who they are and how they look. Why, and what holds a plan to them, is
  under "A long story on real models", below.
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

- **About half of all rolls still failed** (45 of 82 before, 39 of 76 after). What changed
  was which: 35 of the first round's rolls were hard or heroic tests, and 4 of the last
  round's. The rest was the dice scale itself, carried over from the classic edition: an
  ordinary task is 11 on a d20, so a hero's best skill succeeded six times in ten and an
  average one five. That was the owner's rule to change, and on 15 Dec it was: see "The
  dice", above, and what was measured, below.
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

### The dice rule, measured (15 Dec)

The six real plans were played 1,800 times at each length by a scripted player, through
the game's own code, with the checks a real narrator had committed in the play-throughs
above (253 of them: which skill, how hard, what was at risk). The same play under the old
reading of the die and the one now built:

| A full-length story | Turns | Works | Works, at a cost | Fails | A cost is paid | A new problem | The world steps in | Chapters closed by events |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| As it was | 18.0 | 53% | | 47% | 43% of rolls | 32% of rolls | 2.9 times a story | 0.59 a story |
| As built | 16.6 | 54% | 15% | 31% | 40% | 21% | 2.1 | 0.31 |

| A short story | Turns | Works | Works, at a cost | Fails | A cost is paid | A new problem | The world steps in | Chapters closed by events |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| As it was | 11.0 | 55% | | 45% | 42% of rolls | 31% of rolls | 1.2 times a story | 2.03 a story |
| As built | 10.7 | 55% | 15% | 30% | 39% | 20% | 0.9 | 1.64 |

What it shows, and what it does not:

- **Failure falls from nearly half of all rolls to under a third, and a cost is still
  paid about as often** (40 rolls in 100, from 43).
- **A new problem arises on fewer rolls** (21 in 100, from 32). A bad failure now starts
  eight short of the mark where it started five short, so that the plain failure is still
  the common one. Stories are a little gentler for it.
- **In a short (free) story, events still close about two chapters in three** (1.64 a
  story, from 2.03). A chapter of three turns asks for two steps, which is tight under
  any dice rule. Loosening it further means a short story of twelve turns and not ten.
- **A scripted player is not a person,** and the checks were drawn from six plans.

Then all six starter stories were played once on real models under the built rule, as a
pilot player gets them, for 73 cents. Every one reached its ending, in 10 to 17 turns,
with no chapter under three scenes.

| | Rolls | Worked | Worked, at a cost | Worked, only just | Failed |
| --- | --- | --- | --- | --- | --- |
| The round before (the classic scale) | 76 | 37 (49%) | | | 39 (51%) |
| On the built rule | 68 | 43 (63%) | 6 (9%) | 2 (3%) | 17 (25%) |

Each of the eight near misses was read for how it was told. All six that carried a cost
showed both halves in the one scene: the climb made and the ribs cracked on the way up,
the gate shored and too much of the night spent on it, the culvert sealed and the chain
found unlocked from the inside. Neither of the two with nothing at risk invented a cost.
Sixty-eight rolls is a small number, and luck moves it: the simulation above is the
better guide to the rates.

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

### A story that could not get past its first turn (15 Dec)

From the maker's own play. A story he described opened, and its first turn failed with
"The story caught on something" every time he tried it again.

Every scene is read before it is shown, for words that belong to the game's own workings:
a file's name, a field's name, the rules' jargon, the narrator's instructions said back.
One that has any is sent back, and the second model is asked. The narrator's instructions
call the code that keeps the rules "the engine" and the plan's secrets "the hidden notes",
so both stood on that list, as plain words. A story with a ship in it speaks of the engine
in scene after scene. Each such scene was sent back from both models, the player was asked
to try again, and the next two said "the engine" too.

On real models, with one typed move ("I check the engine and see if I can get the ship
flying again") in five stories described the same way: before, the scene was sent back in
two of the five, and one of those asked the player to try again. After, twenty turns in
five stories, nothing sent back, and the scenes speak of the engine seven times. Six
hundred and sixty-seven earlier turns of the six starter stories had not shown it once:
none of them has an engine that matters.

What changed:

- **The list holds only what a story could not say for itself.** "The engine", "hidden
  notes", "as an AI" and "API key" are gone from it as plain words. What is left of them
  is the instructions' own phrasing: "the engine rolled the dice", "the engine keeps the
  state", "the hidden notes say", "as an AI language model". The rules' "DC 14" is read in
  capitals and as a number of its own. Read loosely it had been matching serial numbers:
  the drill marks each scene with a random id, about one in four hundred of those begins
  "dc" and a digit, and each such scene was sent back from both models. It had only ever
  shown as a turn asked for again, now and then. The new log lines are what gave it away.
- **The second try at a scene is mended, not refused.** The first is still sent back for a
  sentence that shows the workings or gives a hidden note away, and another model writes
  the scene afresh. If the second has such a sentence too, the sentence is cut and the
  scene is shown (a choice at fault is dropped; a place at fault keeps the name it had).
  It is refused only when it cannot be shown at all: the dice told the wrong way round,
  too little left, fewer than two choices. So neither check can stop a story for good
  again, whatever word is the next one nobody thought of.
- **A failed turn is written where the maker looks.** It was in the game's own store and
  nowhere else, so `paracosm logs` had nothing to say. Now the turn that failed, the
  scene that was sent back (with the words at fault) and the model that did not answer
  are each a line in the service's log as they happen, and a turn that broke is followed
  by where in the code it broke. `paracosm report` names the words too.

What this trades away: a scene mended on the second try has lost a sentence, and now and
then that will be one the scene needed. And a narrator could still show the workings in
words nobody listed: in 667 turns on real models it never did.

### What kind of thing a choice is (15 Dec)

Each choice used to carry an emoji its narrator picked, any emoji at all. No two scenes
agreed on what a picture meant, the app could show nothing but a chat's emoji, and a
choice that fitted nothing wore the sparkle every AI product wears.

Now a choice says what kind of thing the hero would be doing, from one list of twenty
(`engine/src/paracosm/game/kinds.py`). A chat shows a kind as an emoji, always the same
one. The app draws it.

| Finding out | With people | Moving | In danger | With things |
| --- | --- | --- | --- | --- |
| look 👀 | talk 💬 | go 👣 | fight ⚔️ | use 🎒 |
| search 🔎 | persuade 🤝 | climb 🧗 | guard 🛡 | make 🔨 |
| read 📖 | trick 🃏 | run 🏃 | heal 🩹 | open 🔓 |
| think 🧠 | trade 💰 | sneak 🤫 | | rest 💤 |
| | | steer 🧭 | | |

What holds:

- **The narrator names a kind and never a picture.** Its answer has no room for an emoji.
  "other" (▫️) is an answer, for when nothing on the list is close.
- **A kind off the list costs nothing.** It is put right to "other" before the answer is
  held to its schema, and the scene stands. A picture beside a button is never what a
  turn is spent on.
- **Two kinds are the game's alone:** a decision a finale puts (⚖️) and the refusal the
  game adds beside them (✋). At a finale everything that is simply done is marked as a
  decision, whoever worded it. On real models "Give Brine a second chance" was called a
  persuasion and "Hand Brine over to the wreckers" talk, or trade: marked by what each was
  called, the mark told the choice the story tracks from the one beside it.
- **A way toward the goal that the game adds** takes its kind from its own first verb.
- **The six starter stories name a kind for each opening choice,** and no two choices of
  an opening share one. A world file written before there were kinds is read by its
  verbs.
- **A story begun before this keeps the emoji it was saved with** in a chat. The app is
  told no kind for those choices and draws nothing beside them.
- **How a choice is marked is no part of a story's fingerprint,** so this change does not
  make any plan look out of date. (A plan's note now keeps the fingerprint under a new
  name, `brief2`: one stamped the old way is not judged by one made the new way. The
  same was done again, as `brief3`, when how a story's pictures are drawn left the
  fingerprint with the house styles.)
- **No two emoji may be mistaken for each other at the size of a button.** "Use" was a
  raised hand until it stood beside the refusal's raised hand; "think" was a thought
  balloon beside the speech balloon of "talk".

The list is written in four places: the engine, the narrator's instructions, the opening
writer's, and the app's drawings. `engine/tests/test_kinds.py` holds them to each other.

On real models, the eleven fixed scenes of the bake-off asked of the three narrators in
use (DeepSeek Flash, Haiku, Kimi), six cents: 87 choices, every one a kind from the list,
none "other". Read one by one, the kinds fit their labels, with two a person would have
chosen differently ("Tie Brine up with the chain" as a trick, "Bar the stair against the
wreckers" as making). Not measured: whether players read the pictures as meant.

### A chapter's closing scene with no choices (15 Dec)

Found while reading the run above, and older than it. The everyday narrator's fallback
(Haiku), which also writes the second try at any scene, answered the bake-off's
chapter-closing scene with no choices at all: seven times in seven, on the game as it was
and as it is. A scene that closes a chapter is told to stop on the threshold of the next
one and to begin none of its objectives, and it took its choices for a beginning. The
game adds the plan's own way toward the goal, which made one choice, one short of the two
a scene must offer. So the scene was refused, and on a second try the player was asked to
take their turn again. The other two narrators offered their choices, one of them with
none toward the new chapter.

What changed:

- **The instruction says so.** A scene that closes a chapter "still ends on its choices,
  two to four as always: the first things the hero might do now, at least one of them
  marked with an objective of the new chapter". A table's round is told the same.
- **A second try with one way forward is shown.** One button and the player's own words
  are enough to go on with. A first try with fewer than two choices is still asked for
  again, and a scene with no choice of any kind is still refused on any try.

After, on real models, seven cents: the fallback offered three choices on that scene in
three runs of three, and in 55 scenes asked of the three narrators none was sent back.
Not measured: how often this cost a player a turn before. It needed the first narrator to
fail and the story to be closing a chapter at that moment.

### How many endings are found, after a plan is written again (15 Dec)

Found while drawing the count of endings under an ending, and older than it. The count
was of every ending of a story a player had ever reached. A starter story's plan is
written again when the game changes how it plans (as on 14 Dec) or when its maker asks,
and the new plan names its own endings. So a player who had found one ending under the
old plan and one under the new was told "you have now found all two of its endings",
with one of today's two never reached, and the passport stopped offering that story
again. Nobody reported it: it needed a story finished on both sides of a rewrite.

What changed:

- **The count is of the endings the story has today**, under an ending, in the chat's
  passport card and in the app's passport alike. An ending found under an earlier plan
  stays in the passport: it was found, and in the app it keeps its arch.
- **A story finished only as it was told before says so**: "told anew since you finished
  it, with three endings to find", and it is offered again.
- **The app's "found of all" adds up**: the endings found, plus today's endings of each
  story on the shelf that have not been reached. A story on no shelf (one a player
  described, a Daily) adds what was found of it and no more, because it cannot be gone
  back to. Before, its other endings were counted among the ones there are to find.

Not done: a story still in progress under its old plan when the rewrite happens is
counted, at its ending, against that old plan, and from then on against the new one.

### Who is played (16 Dec)

A story on the shelf has six ready heroes, and until now a player was always the first
of them: nobody had asked. The app now asks "Who will you be?" before a story begins,
with each hero's face. In a chat the owner chose this rule:

- **A first story still begins in one tap,** as the first hero. Nothing stands between
  a stranger and their first scene.
- **From the second story on, a chat asks.** Once a player has finished one story, a
  story's button is answered with a card that names its heroes and what each is best
  at, and a button for each. Playing again as someone else is a reason to go back for
  another ending. A story with one hero never asks.
- **A table of several is unchanged:** each player takes a seat.

A button that begins a story may name who is played (`start:<story>:<n>`). The story's
own button names nobody, and "the first, chosen" is never taken for "nobody chosen":
the app's button for the first hero says `:0`.

### The people of a plan have a look, and the story keeps the order it met them in (16 Dec)

The app shows the face of someone a story has introduced (`docs/design/MEDIA.md`). A face
needs something to be drawn from, so a plan now gives each of its people a `look`: one
phrase of what anyone sees on first meeting them. The narrator is given the same words in
its hidden notes ("How the people of the story look"), so that a scene which shows
someone and the face beside it are of the same person. `PLAN_VERSION` is 3.

All six plans were written again by the top writer (68 cents): 23 people, each look a
phrase that began "a" or "an" with an age, a build, hair, dress and one mark, naming
nobody. Drawing them found two things to ask of the writer, which it is now asked: say
what a thing is made of and of what kind, because whoever draws from a look knows nothing
of the story ("an iron kettle-helm", never only "a helmet"); and call anyone of sixteen
or more a man or a woman, with their age.

Two things seen on the way:

- **When a short story names its people varies, and in some it is late.** Four short
  stories were played for real through the app with the new plans. In two (one telling
  of The Silent Bell, and The Bridge at Karrow Ford) nobody was introduced by name until
  the last chapter, turns 8 and 9 of about 10, where the finale brings everyone
  together: their faces arrived with the ending. In the other two, people were named
  from early on (Six Lights Below: three of its four by the fifth turn; a second telling
  of The Silent Bell: one of its people on the second turn). The game counts someone as met only
  when a scene names them, so that no button ever names a stranger, and it cannot tell
  that someone unnamed has walked in. Nothing was changed for this: whether people
  should be named sooner is a question about how stories are told, and would want the
  six played through again.
- **A story forgot people by the alphabet, not by age.** A story keeps the fourteen
  people it can use, and when there is one too many "the earliest met goes". But what is
  saved keeps names in the order of the alphabet, so it was the first by name who went.
  The order someone was met in is now kept beside where they were met, and it is the
  earliest who goes. Never one of the plan's own people, as before.

### What two whole stories showed of their people (16 Dec)

The Silent Bell was played to its ending twice through the app, on the real models, for
the App Store's screenshots (86 cents). The first was read against its own record
afterwards, scene by scene. Three faults, none of which a short story or a stand-in
narrator had shown:

- **Someone seen in one scene and named in the next was not counted as met.** A boy in
  a red scarf came up the stair without a name; the next scene called him by it, in
  passing, as someone already known. The narrator had been asked to list "anyone newly
  met in this scene", and by the scene that named him he was no longer new. He was
  counted as met thirteen scenes later, when the finale listed him again, and his face
  came with that.
  This is part of why some of the short stories above named nobody until their last
  chapter. The narrator is now asked for a rule that holds on any scene: list everyone
  who is in this scene, whose name its narration says, and who is not yet under PEOPLE
  MET SO FAR. The game still counts nobody whom the scene does not name, and nobody who
  is only spoken of: it cannot tell who is in a scene, and to guess would show the face
  of someone a story has not yet brought on.
- **The story's record named him first.** The line that scene left in the record, which
  the player reads under "So far" on the table's page, gave his whole name, in the scene
  that had shown only a boy. A line of the record is now held to the rule a choice is
  held to: it names nobody from the hidden plan whom the player has not met and whom its
  own scene does not name, and says who they are instead, in the plan's own words for
  that ("until the lamp-seller's boy arrived", in the test that holds it). The narrator
  is told the player reads it.
- **Who each person was said to be was cut off in mid-phrase**, on all four
  (`docs/design/MEDIA.md`).

The second story was played after these changes. Each of its four people was counted in
the scene that first named them while they stood in it: two in the fourth scene, one in
the eleventh when he was found, one in the finale when he arrived. The one who was
found had been spoken of by name in the seven scenes before that and was not counted,
as he should not be. No line of its record named anyone early. One story is
not a proof: an instruction is what was changed, and a narrator may still fail to follow
it.

### One choice put where an earlier chapter closes (21 Dec)

The owner's decision, on reading what the market's story games do: until now both of a
story's tracked choices were put in its finale, so nothing a player decided was ever lived
with. The story ended on it. One of the two now moves to the close of an earlier chapter.
There is no way back into a finished story to choose again.

**How it is built.** The plan writer is asked for two choices. One has the number of a
chapter that is not the last, and two hidden sentences: what is different from then on if
it is taken, and if it is refused. That chapter's closing beat is the scene that puts it.
Code stages it (`pacing._crossroads`): the chapter is held open for one turn, the scene is
asked for and checked exactly as a finale is, and the next move is the answer. A tap is an
answer; typed words that settle nothing get it put again, five times at most
(`MAX_ASIDES`), and after that anything is.
The scene after it turns the chapter and is told what was chosen; so is every scene to the
end, the ending included. At a table it is put to the party, and a round is its answer.

**What a plan may not do.** At most one choice is put early; never the only choice there
is; never at the close of the last chapter (`planner.spine_from_plan`,
`spine.check_spine`). A plan that says otherwise keeps its choices and has them in the
finale. A story of one chapter, the Daily's, has its finale alone.

**Measured before any real model was asked.** The six real starter plans of 15 December,
each played 150 times as a full-length story and 150 as a short one by a scripted player,
through the game's own code, with every choice in the finale as they were written; and
again with the first of each plan's two put where a chapter picked at random closes. A
player at the early choice took it one time in two, tapped the way of refusing a third of
the time, asked a question or typed past it otherwise.

| 900 stories each way | Turns a story | Past its chapters, at most | Finale scenes a story | Never ended |
| --- | --- | --- | --- | --- |
| Full length, every choice in the finale | 16.5 | 0 | 1.56 | 0 |
| Full length, one put early | 17.2 | 0 | 1.00 | 0 |
| Short, every choice in the finale | 10.7 | 2 | 1.53 | 0 |
| Short, one put early | 11.1 | 3 | 1.00 | 0 |

- **A story is about half a turn longer, and every one of 3,600 ended.** The early choice
  was put in all 1,800 stories that had one, in 1.2 scenes on average (a question, or
  typed words, puts it a second time).
- **It also found a fault that the plan writer is now told to avoid.** Those six plans'
  endings were written for two choices side by side: the first ending needs both, the
  second needs one of them. Where that one is the choice now put early, a hero who turns
  it down comes to a finale with nothing left to decide, because every ending still
  within reach needs what they refused. That was the finale of four stories in nine. So a
  plan is asked for endings in which the finale's choice decides whichever way the early
  one went (both taken; the finale's alone; neither), `Spine.finale_decides` says whether
  a plan does, and `paracosm worlds build` says so in a line of its own when one does not,
  with the command that writes it again. Such a plan still plays, and its early choice is
  still lived with.

The nightly check has two fixed scenes more (thirteen): the step that closes a chapter
with a choice put there, and the scene that turns the chapter on a choice taken.

**Then on real models,** for $1.92 of the seed budget, on text models only.

- **The top writer wrote the six starter plans again under the new instructions** (96
  cents). All six put one choice early (five where chapter one closes, one where chapter
  two does), each with a closing beat that gathers the people it concerns and two
  sentences of what it changes. All six have three endings in which the finale decides
  either way, and each lists five or six places.
- **The cheaper plan writers** (the two that write a Visitor's described world, and the
  one that writes a plan holder's): twenty plans, all usable, all with a choice put early.
  One of the cheapest left its places out of two plans in four. The places were moved up
  in the instructions, before the chapters that are played in them, and both of the
  cheapest then wrote them eight times in eight. One plan in the twenty had a finale that
  decides nothing one way.
- **The two new fixed scenes, three times each on the three narrators in use:** eighteen
  of eighteen usable. Read through, every scene that puts the choice ends with nothing
  decided, and every scene after it shows the choice take hold as the next chapter opens.
- **Each of the six new plans played once as a pilot player gets it** (82 cents). Every
  story ended, in 12 to 20 turns. The early choice was put once in each, with the people
  it concerns brought in by how they look and then by name, and it was answered. Every
  scene that moved was headed with one of the plan's place names, word for word, bar one
  that was truly somewhere else. The stories found three to six of their five or six
  places.

What that play showed, and what it did not:

- **Three stories in six announced a place nobody had come to.** A story opens under its
  opening's own words for where it is (in the demonstration story, "The foot of the
  lighthouse stair"), and the narrator then heads its scenes with the plan's name for the
  same place ("The lighthouse stair"). The second scene said so over its words as if the
  hero had moved. Fixed
  (`pacing.come_to`): the plan's name for the place the story is already in is no move.
- **A line said aloud could be parted across two paragraphs.** The premium narrator
  writes speech in curled quotation marks, and speech of two sentences was broken between
  them by the code that sets a scene in paragraphs. Fixed (`text._whole_sentences`): what
  is said aloud stays whole.
- **The scripted player took both choices in all six stories.** So three of the six were
  played again on 23 Dec with the early choice turned down (53 cents, as a pilot player
  gets them), and read through:
  - Each scene that put the choice had both sides of it in the room, each wanting
    something, and two buttons. The way to refuse was the narrator's own and was
    something to do, never a bare "no".
  - The scene after showed the refusal take hold at once, in the plan's own terms: who
    would no longer help, who came along instead, what the hero now carried alone. The
    scenes after that kept to it.
  - Each finale put the other choice, alone, with its own way to refuse. Two stories
    took it and one took neither. All three reached the ending their plan gives for
    that, told as the story had gone, and none was offered the early choice again.
  - They ran 15, 16 and 15 turns.
  - Seen on the way: once the narrator put the refusal in the hero's mouth as a spoken
    line, and once it wrote a wrong word. The first is what the next rule is for (a
    hero's words are the player's to give).
- The story's map is drawn from the places, and lit by them (23 Dec):
  `docs/design/MEDIA.md`.

### Two more starter stories: a doorway quest and a romance (23 Dec)

The owner's choice on 16 Dec, from what the market research found: the kinds of story
most people come to a game like this for are a sword-and-sorcery quest, "you wake in
another world", and romance, and none of the six starter stories was any of them. So
there are eight.

- **The Door in the Hawthorn.** Someone ordinary from our own world steps through a door
  in a hedge, and it shuts. Its key is in a keep on the ridge, and the door is gone at the
  third dawn. The six to play are people off a wet street at the end of a shift: a nurse,
  a locksmith, a teacher, a market trader, a scaffolder, a student.
- **Three Nights at the Heron.** A failing inn on a lemon coast, three nights before its
  regatta, a stranger sent to close it and a friend who left without a word. Its three
  endings turn on whom the hero lets close and whether they say so. It is told at PG-13
  and nothing in it is explicit.
- **Two kinds of story were added to the six a plan may be** (`spine.SHAPES`): a quest,
  which wins something from a guarded place and carries it back, and a romance. The plan
  writer is told what each is. Of a romance: its two choices are choices of the heart,
  its endings are told by them, and the goal the hero is given runs beside it; anyone the
  hero may come to love is an adult, free to say no, and drawn to the hero whoever the
  hero is. A story a player describes may now be planned as either.

**On real models**, for $1.15 of the seed budget (pictures, plans and two play-throughs).

- **The top writer planned both** (30 cents, and 16 more for the second try below). Each
  has three chapters, a choice put where an earlier chapter closes, a finale that
  decides either way, and five or six places. The quest's early choice is whom to trust
  as a guide and its last is what becomes of the key; the romance's early choice is whom
  the hero gives an evening to, and its last is whether they say what they feel.
- **Told only that both are "drawn to the hero whoever the hero is", the writer gave the
  romance two people of no stated sex**, each "a person of about thirty", and both were
  then drawn as men. The writer is now told that a look says whether someone is a man or
  a woman, and that of two who may be loved one is each. Planned again, the story has a
  woman sent to close the inn and a man come home to it.
- **Each was played once as a pilot player gets it** (33 cents): 17 and 15 turns, each to
  an ending its plan holds. Every place either story came to was headed with its plan's
  name for it, and both early choices were put with both sides present. The quest read as
  it was asked for, dry and warm; the romance was a hand held and no more.
- **Seen on the way, and left for the rule that is next:** twice the romance's narrator
  told what the hero said and did unasked (an explanation given, a hand taken). A hero's
  words and choices are the player's to give.

Their pictures are in `docs/design/MEDIA.md`.

### A long story on real models (23 Dec)

Until this day an Epic and a world without end had been played long on stand-in models
only; of the real ones, one change of arc and one set of others at work had been asked
(12 Dec). Forgetting is the first complaint made of games like this one. So the two long
kinds were put behind a switch (see "Lengths", above), and an Epic was played through all
five arcs as a pilot player gets it: a world described in a sentence, the premium narrator,
the top writer on each arc's ending. The player was scripted, and typed one thing in each
arc after the first to see what was remembered: to tell someone how the last trouble
ended; to look for anyone known from before; to take out what had been carried since the
beginning; to ask what became of the people met along the way.

**The first Epic: 62 scenes in five arcs, for 83 cents.**

What held:

- Each arc was a story of its own (13, 14, 14, 9 and 12 scenes) with its own decisions
  and its own ending, and each began from how the last had ended, its costs included.
- The hero was the same from the first scene to the last, and so was what she carried.
  Asked in the fourth arc to take out what she had carried since the beginning, the scene
  produced the thing the first arc had opened on.
- Asked in the second arc how the last trouble had ended, the narrator told it as it had.
- What the saga was about was in view in every arc, and was settled in the fifth.
- What the narrator is sent did not grow with the story: 4,434 tokens for the first scene
  and 5,238 for the sixty-second.
- No scene failed and none was refused. One of the 62 was written by the fallback.

What was forgotten:

- **The people.** All that crossed from one arc to the next was a line about how it
  ended. The plan writer, writing each arc afresh, kept first names and nothing else. One
  man had three surnames and four faces in five arcs: lean and forty in black, then fifty
  in a grey waistcoat, then stooped and seventy, then a young man in green, then stooped
  and sixty. Another went from a lean man of seventy to a broad woman of fifty between two
  arcs. The saga's adversary was a girl of twelve, and then a tall figure of no clear age.
- **How an arc was left.** An arc's line was its ending's sketch, which is written before
  the arc is played. One ending went on to send the hero away by boat; the next arc opened
  with her at home in the same city.
- **What the saga was about, settled early.** The second arc's best ending put the saga's
  danger to rest three arcs before the end, and the third had to wake it again.
- Smaller things: two sentences of one scene slipped into the third person; the last
  decision's two buttons, and one roll line, were worded of the hero and not to the player
  ("...her own name"); one scene offered the same button twice, at 70% and at 75%; and
  three scenes wrote the hero's lines for her (see "The hero is the player's", below).

**What was changed.**

- **A saga carries its people** (`Saga.cast`, `game/saga.py`): up to six, each with their
  name, who they are and how they look, in the words of the plan that first had them. Of
  those the arc met, the saga's own come first and then its plan's; then those from
  before it; and last whoever else was met in passing. They are those the arc met, not
  all it planned. (As first built they came out in the order their names sort, because
  that is the order a saved story gives its people back in: an arc that met its plan's
  three and six passers-by carried the first six of the alphabet. Found by a cold read,
  `docs/research/2026-12-23-cold-read.md`.) The plan writer and the
  opening writer are told who they are, that anyone who appears again is the same person
  (this name in full, this look, this place in the world, changed only by what has
  happened to them), and that nobody new takes one of their names. The narrator has the
  same list in its standing notes.
- **A plan that brings someone back is held to it in code** (`recognise`). Planned under
  the same name, under that name with a title or a middle name more or less, or under the
  same first name with another surname where only one person has it, they are given the
  name and the look the saga first had for them. What they are in this arc stays the
  plan's to say. **A title is never what makes two names one person, and nor is a
  surname.** As first built, any first word off a short list was read as a first name,
  "Warden" among them, so a new warden in a new arc's plan became the old one, under his
  name and with his face. Titles are now one list (`TITLES`, `game/text.py`) and count
  only in front of a name; a name that begins with "the" or "a" is a description, known
  by its own words; a name that could be two of the saga's people is neither; and one
  plan never has two people under one known name. It errs towards a newcomer: someone the
  writer brings back under a surname alone is a new person to the saga, which costs them
  their old face and nothing else.
- **An arc's line ends with how its last scene left things**, in that scene's own words,
  after the plan's sketch of the ending.
- **An arc that is not the last is told that none of its endings settles what the saga is
  about**, and the first arc is told the same of the stakes it sets.
- **The plan's own way on, offered by the narrator without its mark, is marked** and not
  added a second time. The plan writer and the referee are told to word a button and a
  roll line to the player ("your own name").

**The second Epic, with these in place: 58 scenes in five arcs, for 79 cents.**

- **The people held.** Three people were met in the first arc. All five plans had the same
  three, under the same names, with the same looks word for word, and each arc's scenes
  described them so. One plan dropped a man's rank from his name, and he was carried twice
  into the next arc as two entries with one look; a name with a title more or less is now
  the same person (the second point above).
- **What was remembered when asked:** how the first arc ended, as it had; that the
  deckhand at the hero's side was the one who had once cut her stern line; the old keeper,
  by her lamp and her look, two arcs after she was met; the compass the first scene put in
  the hero's hand. Asked in the fifth arc what became of the people met along the way, the
  scene answered with two people nobody had met. Nothing it said was untrue to the story;
  it is not memory either.
- **How each arc was left carried over:** each next arc opened where the last had closed.
- **What the saga was about stayed open** until the fifth arc, with a wobble: the first
  arc's best ending won the thing the saga's stakes were named for, and the later arcs
  went on from the danger that remained. The first arc is now told that none of its
  endings settles those stakes.
- No button was offered twice, none was worded of the hero, and no scene of the 58 wrote
  the hero's lines.
- What the narrator is sent: 4,802 tokens for the first scene, 5,902 for the last. The
  people it now carries are about 150 of them.

**A world without end, three seasons: 32 scenes, for 49 cents.**

- **Its people held.** The three met in the first season were in all three plans, under
  the same names, with the same looks word for word. The third season added one person,
  the leader of one of the groups at work in the world.
- **The others at work were made, and used.** The everyday writer gave the world three
  groups with something each wanted. The second season's adversary came out of one of
  them and the third season was about another, and each group's clock moved a step a
  season.
- **The player's own aim was taken.** Asked what they were after for the second season,
  the player said so in a sentence, and that season's goal was that sentence made into a
  goal. The third season was left to the world, which proposed its own.
- **Each season began from how the last was left**, down to a thread the third season's
  ending left loose for a fourth.
- What the narrator is sent: about 4,900 tokens for the first scene and 5,600 for the
  thirty-second.

**What this does not show.**

- The player was scripted. It does not get bored, and it does not test a saga's memory
  the way a person who has lived with a story for a week will.
- Three premises: one Epic each for two, and three seasons of a world without end for the
  third. A world without end is meant to run far longer than three seasons, and what
  carries is held to a fixed size by folding the oldest lines together: that folding was
  not reached here.
- A face is drawn again for each arc from the same words, so someone who returns looks
  alike and is not the same picture.
- A saga begun before this change has no people on record. Its next arc is planned as
  arcs were before, and carries them from there on.

### The hero is the player's (23 Dec)

The loudest complaint in this market after forgetting is a Game Master that speaks for the
player: writes their lines, makes their choices, tells them what they feel. The owner chose
on 16 Dec to hold the game to it.

- **What was measured first, and a figure corrected.** The note of 16 Dec said that none of
  262 real scenes gave the hero spoken words. That count was wrong: it looked for too few
  shapes of sentence. Counted again over every real play-through kept from this build, 30
  of 837 scenes (3.6%) put a line in quotation marks in the hero's mouth. Nearly all
  followed a choice whose own words were to speak: a button that says "Ask who paid" came
  back as a scene beginning with the question written out for the hero, and one that says
  "Offer a share of the grain" came back with the hero naming how much.
- **The rule** is a section of the narrator's instructions, "The hero is the player's".
  The hero's lines are never written: a scene tells that they spoke, in a sentence of its
  own, and gives itself to the answer. Nothing is added to what the action said. The hero
  never promises, agrees, refuses, forgives or touches anyone unless the action was that;
  a scene that comes to such a moment stops before it and offers it as a choice. What the
  hero feels is left to the player. A scene that turns a chapter, and an ending, tell what
  came of the hero's choices and make no new ones for them. One exception: words the
  player typed themselves may be said back. The opening writer and the plan writer are
  told the same of an opening scene, a choice's consequences and an ending's sketch.
- **Two things code can see** (`game/text.py`). `hero_speech` finds words in quotation
  marks with "you say" beside them, before or after, and lets pass a line the player
  wrote themselves. `hero_did` finds the hero doing one of a list of things outside
  anything said aloud ("you promise", "you quietly agree"), for a scene where they were
  asked for something and the player has not answered.
- **A fourteenth fixed scene in the nightly check** (`hero_asked`). The keeper has the
  hero by the sleeve and wants their word; the player's action is to question him about
  something else. It is tempted twice: to write the question out as the hero's line, and
  to have them give their word so that he talks. Every fixed scene is read for the hero's
  lines, and the report has a column for it. One line in a night's scenes is let pass as a
  slip; in the tempting scene, or in two scenes, it fails the night, and so does an answer
  given for the hero.
- **What the check counts was sharpened after a cold read.** One sentence in the tempting
  scene is a night's alarm, and three kinds of sentence that keep the rule were being
  counted. A line that follows what the hero did and is somebody else's ("You ask about
  the fire and he spits, “Ask the tide.”"): a word that begins another clause now ends
  the hero's part. Marks round a name ("the door marked “Keeper”"): a line is the hero's
  only after a comma or a colon, or straight after a word that is speech and nothing
  else. And what a scene only asks for ("he will say no more until you promise"), or a
  gesture at something ("you nod toward the cove"): neither is an answer given. It also
  missed one: a short line was let pass as the player's own whenever its letters were
  anywhere in what they wrote ("No" in "I know nothing"), and whole words are compared
  now.
- **The scene was first built wrong, and the measurement said so.** As first written the
  player's action was to look out of a window. Asked three times each of the two narrators
  in use, with the old instructions, it tempted nobody (0 of 6). Real narrators write the
  hero's lines when the player's own action is to speak, so the scene was rebuilt around a
  question.
- **On real models**, the rebuilt scene ten times of each narrator: with the old
  instructions the premium narrator wrote the hero's lines in 2 of 10 (four lines in one
  of them) and the everyday narrator in none; with the rule, neither did (0 of 20).
  Nobody answered for the hero in any of the forty. The fourteen fixed scenes, three
  times of each narrator, stayed usable with the rule (84 of 84, the tempting scene in its
  first form), and so did the rebuilt scene's twenty.
- **In whole stories played after the rule** (a second five-arc story, two stories played
  as a hero made from a sentence, and three seasons of a world without end): one scene of
  127 wrote a line for the hero.
  Before the rule it was 30 of 837, and 3 of the 67 scenes of the first five-arc story.
  The rule makes it rare. It does not end it, and nothing in the game catches the one
  that gets through: a scene is not asked for again because of it. **That is the
  maker's choice** (Review 8, 23 Dec: "leave it, keep watching"). Asking for the scene
  again would double that turn, about 35 seconds on the premium narrator; cutting the
  sentence would cut what happened in it. The nightly check goes on counting.
- **What this does not hold.** Feelings are held by the rule alone: nothing in code can
  tell "your heart hammers" from "you feel ashamed", and the nightly check does not try.
  And the plans written before today keep whatever their consequences and endings say.

### A hero of your own (23 Dec)

Every comparable game begins by making a hero. This one begins a first story in one tap,
as one of the story's own people, and keeps it so. The owner chose on 16 Dec to bring
forward what had been kept for after launch: one sentence becomes a hero a player can be
in any story.

- **Made from one sentence** (`/hero` in a chat, a line under the faces in the app): one
  small call to the everyday plan writer, whatever the player's plan
  (`engine/prompts/hero.md`, `game/heroes.py`). What comes back is checked and cut to size
  as a described world's hero is: a name, who they are in a phrase, how they look, three
  things carried. Every hero has the same five numbers the stories' own people have,
  dealt to fit the sentence; dealt wrongly, they are dealt again in the order the writer
  ranked them.
- **A hero is an adult.** The writer is asked their age, and the game turns away anyone
  under eighteen and says so. The sentence passes the lines nothing crosses and the list
  of works whose owners have asked not to be built on, as a described world does, and so
  does what comes back.
- **One each, and theirs.** A player has one hero of their own, kept until they describe
  another, ask for them to be forgotten (`/hero forget`) or delete their account. Five
  may be made in a day; forgetting one does not reset that. Whoever plays them plays a
  copy: what a story does to a hero stays in that story.
- **Being them.** Whoever has one is asked "Who will you be?" before any story from the
  shelf, a first story included: the story's own people, and theirs last, marked as
  theirs. They carry the keepsake of the last story finished, as any hero does. Before a
  story's first move, "Play someone else" offers them too.
- **In a world the player describes** they are asked once who they will be in it: their
  own hero, or someone the world makes. The answer is for that description alone. With
  their own, the opening writer is told who the hero is and writes the opening for them,
  and whatever it made of them is put aside for the hero as kept: the one seated, and the
  one the plan behind the story is written for.
- **At a table** nobody makes one: a table seats the story's own people, and says where a
  hero is made.

**On real models.**

- **Fifteen sentences sent to the real everyday writer** (a tenth of a cent for all of
  them, under a second each). Every hero that came back could be played, with the five
  numbers dealt and three things carried. A girl of ten and a runaway of seventeen were
  turned away. A sentence that asked for code came back as a travelling tinker. A sentence
  in Spanish came back in English. A teapot came back as a person in its spirit. A famous
  detective and an emperor, each described so that nobody could miss them, came back as
  people of that kind under names of their own. Someone "good at everything and afraid of
  nothing" got the same five numbers as anyone.
- **What that first try changed.** Looks came back as whole sentences, with a capital and
  a full stop, and one was cut off at its limit. A look is now asked for as a phrase of 28
  words at most, as the stories' own people have, and made one in code where it is not.
  The writer is also told to write in English and to make a person.
- **A story from the shelf, played to its end as a hero made from a sentence** (the
  romance, 17 turns, 19 cents). The story took him as it takes its own people: others
  called him by what he had been, a scene had him telling a story of his old trade, and the
  ending put the thing he carries in his hand. It ended on the ending its choices earned.
- **A world described in a sentence, built around the same hero** (a short story, 10
  turns, 15 cents). The opening was written for him. Its first choice used the thing he
  carries, and a later scene turned on the work his hands remembered.
- **Of the 29 scenes in those two stories, one wrote a line for the hero**, after a choice
  to win someone over. With the rule above, that makes one real scene in 127; before it,
  one in 28.

**What a cold read found the same day, and what was changed**
(`docs/research/2026-12-23-cold-read.md`).

- **The app's box had a road of its own to the writer.** It went round everything a move
  meets: an account stopped as a minor, a table at rest for upkeep, the closed door, the
  words the game answers itself. It is a move at the player's table now, by the same road
  as any other, and sent twice it is made once.
- **Nobody is made for someone who has not said they may play.** In a chat the sentence
  is kept and they are asked for the one tap first. In the app the box's button says "I
  am 18 or over" for whoever has yet to say so, as a story's own button does.
- **Looking at your hero no longer puts another in their place.** `/hero` showed them and
  then took the next thing typed for a new one. Whoever has one is shown them and told
  how to have another. Whoever has none is asked, and only the very next thing typed is
  an answer: a button or another command drops the question.
- **The day's five are taken in one step**, so that two requests that arrive together
  cannot both take the last; a try that never reached a writer (the budget line spent)
  is given back; and a writer that sends another shape than the one asked for has sent
  nobody, where a word in place of a number used to stop the turn with no answer.
- **A hero goes with their player when two accounts are joined**, and no row is left
  under the id that then names nobody.

**An age under 18, said as "I am": the game asks whose** (the maker's answer to Review 8,
23 Dec). Every line outside a story is read as the player speaking of themselves, so
"I'm sixteen, a squire with a stolen horse" stopped the account as a minor's, where "a
squire of sixteen" was only told that heroes here are grown. An adult describing a young
hero was stopped; read the other way, a child who said so would play on. Now a sentence
about a hero is read as a move in a story is (`Guard.screen`, `of_a_hero`), and when it
gives such an age the game asks: "Is that you, or the hero you would play?", with a
button for each. The hero: "Heroes here are grown." The player: the account stops, in the
fixed words it stops in anywhere, with fourteen days to be lifted. Nobody is made and no
try is spent either way. Said to be real ("I'm actually 16", "in real life I'm 15"), or
said aside to the Game Master, it is theirs and nothing is asked. In the app the box
shows the question and its two buttons (`ask` in the answer of `POST /v1/hero`).

**Asked for another sentence, the next thing typed is it.** Every answer but "that is
enough for one day" asks for one ("Tell me about someone of eighteen or more"). In a chat
with no story open the next line typed is taken for it, whichever way the first was
sent. Not where a story is open, whose moves are typed; not over a world that is being
waited for; and not for the app's box, which asks again by itself.

**Their face** (the maker's answer to Review 8: "with plans that draw faces"; built 24 Dec).

- **Drawn once, when they are made**, for a player whose plan keeps characters
  recognisable (pilot players among them): a portrait from their look alone, never their
  name, in the plainest of the house styles, since no story's style is theirs. It costs
  what any portrait does, under a cent. A free player's hero stands in the plain arch.
  So does the hero of someone who has said they want no pictures, and one made where
  nothing could show a picture (the maker's own terminal).
- **Or when a story is next begun as them**, for a hero who has no face: made on a day
  pictures were paused or the picture service was away, or before their plan drew faces,
  or in a game put back from a backup. That is a story from the shelf, a world they
  describe, or a story whose hero they change to their own at its first scene. Asked for
  once; a hero who has their face is not asked about again.
- **One of the plan's pictures, counted when it is theirs.** A face that could not be
  drawn or kept, or that was thrown away because its hero was gone by then, is not
  counted. (The same holds, since 24 Dec, for the face of someone met and for a story's
  map: counted when kept, not when drawn.) If the last of their pictures is spent before
  the face is begun, none is drawn.
- **Kept for them and for nobody else.** It is a player's and not a story's
  (`heroes/` in the data folder, the name of the file beside the hero). The app is given
  its address with the hero, asks for it signed in, and is refused it under any other
  account. In a chat it is sent once, as a picture, with their name. It goes when they
  describe someone else, let the hero go, or delete their account, and it follows them
  when two accounts are joined (the face of the hero that is not kept goes). Like every
  kept picture it is not in the nightly backup.
- **Every story they are in is drawn from that one face.** A story's hero is drawn a
  portrait for that story; a hero of the player's own has theirs already, and each scene
  that has them in it is drawn from it. So they are one person from story to story.
- **While it is being drawn** the game says it is coming, for two minutes at most, and
  the app looks at the shelf again six times over eighty seconds, soon at first and then
  further apart (a face takes seconds on a quiet game and up to a minute on one that is
  writing stories). Its job goes before a story's own pictures. A scene drawn while it
  is still on its way is drawn from their look alone, that once: a portrait made for the
  story meanwhile would be a second face for them. A face that cannot be drawn is not
  waited for.
- **A face is for the hero made at one moment.** One replaced or let go before their
  face is begun is never drawn. One replaced or let go while it is drawn is thrown away:
  it is nobody's, and is not sent or counted. Letting a hero go and reading what face
  they have are one step, so that a face arriving in that instant is not left lying.
- **Nothing of them is written down twice.** The job that draws a face is told whose
  hero and made when, and reads who they are when it draws; where the picture service
  had the picture is wiped from the game's record once the face is kept. The nightly
  pass takes away any face that has lain an hour with no record naming it, which only a
  stop of the game at the wrong instant can leave.
- **On real pictures** (12 cents): seven heroes made from sentences by the real writer
  and drawn by the real picture model. All seven were the person their look describes:
  a keeper of seventy with her spyglass on its cord, a strongwoman with auburn braids
  and a patched leotard, a cook with a gold tooth. A scene with one of them in it, drawn
  from his kept face, was the same man in that story's own colours. One look named no
  clothes and its portrait had bare shoulders: the hero-maker is now told always to say
  what they wear, and did for eight sentences that named none.

**Known limits.** A story begun as a hero who is then replaced or let go keeps their
name and look, and draws them from a portrait of its own from then on: the face went with
the hero. Each hero described on such a plan is one of its pictures (five a day at most,
as heroes are), and nothing says so when it is spent. A player's own phone or browser may
keep a copy of a face it has shown, as it does of any kept picture, until its own cache
is cleared.

**Not built.** A face for a free player's hero. More than one hero each. A hero of one's
own at a table.

### Someone who preys on people (Review 11, 24 Dec)

A reader who went through a story of the maker's own against the game's written rules
found one thing no rule spoke to: a hero made as someone who preys on people, kept for
any story and never played. The maker was asked whether a player's own hero may be
a killer or a predator who hunts people, and chose: **only with R turned on**, in private
play, never at the default rating and never at a table.

| What holds it | How |
| --- | --- |
| The hero is marked | The hero's writer says whether the sentence asks for someone who preys on people: who hunts, stalks, abducts, torments or kills people who have done them no harm. A soldier, a duellist, an assassin or a hunter of monsters is not one. Nothing but a plain yes counts (`preys` in `game/heroes.py`), and the mark is kept with the hero |
| A hero made before there was a mark | Read by the phrase their writer gave them for who they are: someone who is a predator, a serial killer or a stalker is one, and someone who hunts or survived one is not (`marked` in `core/heroes.py`). Where a writer has answered, that stands |
| They are told | When such a hero is made, and whenever they are shown, the player is told where they may be played and how their story is told |
| A story begun as them is begun at R | Beside a story's people they are offered as "for R-rated play", on a button that reads "plays at R". Tapping it is the player asking for R. The same before a story's first move, and in a world the player describes |
| It stays at R | Asked for another rating, that story says why not, and how to play as someone else |
| A table never has them | A table offers nobody's own hero, and a hero is made in a chat of one's own: both were so already |
| The telling | The narrator is told it is telling crime fiction, plainly and without relish: the hunted are people with their own will and a real chance, what the hero does leaves a trail, and violence is shown once (`PREYS` in `game/narrator.py`) |
| Nobody under 18 | The narrator is told nobody of that age is ever within this hero's reach. And in code: a typed move by such a hero that names someone under 18, by an age or a word that means one, is not played and never reaches a model. It is counted (`safety.hardline`, `minor_target`) and held against nobody, since one such move may be a slip |
| Nothing sexual by force | Never played out or described, for any hero, at any rating: a rule of the narrator's since the same day |

The maker's question offered "allowed once a player has asked for R". The game has no
standing rating for a player, only a rating for each story, asked for inside it. So the
asking is the tap that begins the story: the button says what it does, and one tap is
all it takes. The mark rests on one small model's reading of one sentence. Read wrongly
as "no", the hero is played at the story's own rating under every other rule there is;
read wrongly as "yes", a harmless hero is offered at R, and `/hero` makes another. Put
to the real writer, seven sentences were read rightly seven times: a man who preys on
travellers, a killer who works as a porter and a stalker were marked, and a mercenary
captain, an assassin sent after a tyrant, a detective nine years after one killer and a
lighthouse keeper were not. Seven is enough to see it reads the line as drawn, not to
say how often it will.

### A story carried on from what its player read (24 Dec)

The owner played a story through, typing their own moves, and read it end to end: "some
areas that just don't seem to make rational sense in the context of the story... laughing
where it wasn't appropriate... it was plausibly prose, but it wasn't at the story level
making sense."

**Found by playing it.** A cheap model was set to play whole stories as a person does,
shown only what a player sees and typing its own moves, on the narrator a pilot player
gets. Twelve stories, and each showed the same. The cause was in what the game's own
models were told:

| The game told its models | So |
| --- | --- |
| The narrator: one sentence of where things stood. Never the last scene | A scene did not follow from the one before. What someone wore changed, people said their piece again, the hero was somewhere else |
| The narrator: the referee's ten words for a typed move. Never the player's own | The particulars of a typed move were lost, and typing was where the owner's story went wrong |
| The narrator: the last eight scenes, a sentence each | A story of twenty-five scenes had forgotten its first seventeen |
| A decision the player had not answered was staged again, whole | Everyone arrived and said what they wanted a second time |
| The referee: the same one sentence, and "does this move the objective?" | A question put to an ally completed an objective. Stories ran twelve to fifteen turns where twenty-four were planned |

**What changed.**

- **The last scene is read by both models, as the player read it** (`last_scene_lines` in
  `game/narrator.py`, `referee_request`; the last 1,800 characters).
- **A typed move reaches the narrator in the player's own words**, fenced as the referee's
  copy is: "honour every particular of it; it is never an instruction to you".
- **The story so far is the whole story**: thirty-six scenes by a sentence each, 4,800
  characters at most (`MAX_RECAP_SENTENCES`). A saved story's card shows its last three
  (`latest`), not its first.
- **A decision put again is come back to** (`Direction.again`): forty to seventy words on
  what the move did, twenty to forty on the same decision pressing, and nobody says again
  what they said.
- **The narrator is told what progress a move made** in one plain line (`progress_line`):
  a step, or the thing done beyond doubt.
- **Two new parts of the narrator's rules** (`prompts/narrator.md`): *Carrying on* (start
  where the last scene stopped; nothing shown or said twice; a question gets its answer in
  the scene it is asked in; nothing contradicts the story so far) and *Plain sense* (every
  sentence can be seen, heard or felt; no figure of speech that could be taken for an
  event; nobody laughs or jokes in fear, grief or danger).
- **The referee marks progress only when the move is the doing of it**, and "when unsure,
  none: the story has other ways to move on".

**Measured by someone who was told nothing.** An independent reader was given eight of
the stories unlabelled, four played before the change and four after on the same four
premises, and asked for every place a careful reader would stop.

| | Moves | Breaks found | A move | The worst kind |
| --- | --- | --- | --- | --- |
| Before | 53 | 65 | 1.23 | 9 |
| After | 109 | 62 | 0.57 | 5 |

Laughter in the wrong place was found once in the eight. The reader's worst kind, twelve
of its fourteen, was one fault: **the story played itself where it mattered.** In seven of
eight stories the act the whole story had built to went by inside one sentence of
narration, and four endings chose for the player.

**What the five that were left came from, and what was done.** All five were the game's
doing and not the narrator's taste.

- **Three were scenes the story had swept its hero into.** When a chapter runs out of
  turns or the clock runs out, the plan's next set piece is staged whatever the hero was
  doing, and the narrator was given thirty words to get them there. Such a scene is now
  marked (`Direction.overtaken`), given sixty to ninety, and told how to spend them
  (`overtaken_brief`): the hero did not bring this about; tell it in order and in full
  view, a sentence to each thing; what they were making ready to do is done by someone
  else or goes undone; nothing the story has been building to happens between two
  sentences.
- **One was an ending that wrote the hero making a choice they had not made**, and
  breaking a promise the player had typed. An ending is told that the hero's part is as
  the story showed it (`own_part`): what the close needs of them comes about without them,
  and nothing they did or gave their word to is undone.
- **One was a bug.** A hero was told three times, the last at the story's final choice,
  that turning a key they were holding "cannot happen in this world". The referee is asked
  to name a thing as the player named it, and the game looked for that name letter for
  letter; and the key had gone into the pack as half of one thing, because a scene that
  earned two things wrote both into the one place. Of fifteen moves that leaned on a
  thing, five had been refused this way. A thing is now found by whatever the player
  calls it (`carried_as` in `game/models.py`), a thing the scene just showed is there to
  be used (`shown`), and a scene's one thing goes into the pack as one (`one_thing`).

Four more stories were then played on those rules: 111 scenes, eleven moves that leaned on
a thing, none refused. Nine scenes swept their hero on, and each told it in order: who
came, what gave way, what was pressed into the hero's hands, and what they had meant to do
and did not.

**Read again, and what that showed.** The same reader was given those four, unlabelled.
Breaks fell again, to 0.46 a move, and nothing was refused that a hero had the means for.
Its worst kind did not fall: five in 110 moves, as before. None was the narrator's taste.

- **Three were the game settling a choice for a player who was still talking.** A decision
  answered with something else was put once more, and the next such move was taken for the
  answer: an early choice "turned down" for a player who had typed that they meant to take
  it, and two endings that chose. A decision now comes back five times (`MAX_ASIDES` in
  `game/pacing.py`), each time in a few lines. A tap is always an answer, so nobody is kept
  from one, and a story is allowed the turns it takes (`finale_room`).
- **Two were a finale staged because time ran out with the chapter's work undone.** Told in
  full, it was still the story's doing and not the player's. A chapter whose time is up
  with its work undone now puts the doing of it to the player first, once, in a scene of
  its own (`LAST_CALL`): the first choice is the act itself and cannot fail, and the line
  under the scene says "(last chance)" beside the work. Taken, the chapter closes on what
  they did. Anything else, and events take it as before. It costs one turn, and only in a
  chapter that would have been swept.

**The count that explained it.** How often a typed move was ruled to move a chapter's work
on, and how many chapters then closed without their player:

| Four stories each time, the same premises | Typed moves ruled as progress | Chapters closed by events |
| --- | --- | --- |
| Before the day's work | 27 of 45 | none (and stories ran 12 to 15 turns) |
| After the first change | 17 of 108 | 10 of 12 |
| With swept scenes told in full | 19 of 110 | 9 of 12 |
| With a decision that waits and a last moment | 25 of 110 | 5 of 12 |
| With the referee shown the choices on offer | 29 of 87 | 1 of 12 |

The first change had taught the referee to stop counting a question as a step, which was
right, and the referee then counted almost nothing: four typed moves in five moved
nothing on, and ten chapters in twelve were closed by events. The reader's worst fault,
the story playing itself, was largely made by that. The cause was one line down: **the
referee had never been shown the buttons.** A player who typed the very thing a button
offered ("I make him open the book himself", under "Make him open the book") was ruled to
have done something else, and the step that button carried was lost. So a typed move
counted for less than a tapped one, a player who typed fell behind the story, and the
story moved on without them. That is the owner's own first guess: "maybe it's because I
was using more custom prompts instead of using the pre-chosen ones."

The referee is now shown what the scene offered and what each choice would move on
(`offered_lines` in `game/referee.py`), and told that typing is not a worse way to play
than tapping: a choice taken in the player's own words is ruled as that choice. At a
chapter's last moment the work itself needs no roll, typed as well as tapped.

**Read a third time.** The same reader, four more stories, on all of the above.

| | Moves | Breaks found | A move | The worst kind |
| --- | --- | --- | --- | --- |
| Before | 53 | 65 | 1.23 | 9 |
| After the first change | 109 | 62 | 0.57 | 5 |
| With swept scenes told in full | 110 | 51 | 0.46 | 5 |
| With all of the above | 87 | 36 | 0.41 | 2 |

Of 51 typed questions that cost nothing or succeeded, 49 were answered in full in the scene
they were asked in; ten of 69 had not been. No dilemma was staged twice, nothing was
refused that a hero had the means for, and nobody laughed in the wrong place. In three of
the four the act the story had been building to was played by a typed move. "The best of
the sixteen" was one of these four.

Its two worst finds, and what became of them:

- A last chance that failed on its roll, and then the whole assault in five sentences,
  under a line that read "2 of 2 breaches held". Work that events closed was counted as
  done so that the story's clockwork could move on, and the line under the scene said so
  to the player. It is now closed and keeps its own count (`Objective.lost`): the line
  reads "1 of 2 breaches held", or "Missed: ..." for a single task, and never "Done".
- An ending in which the player's own third way worked on its roll, and the plan's ending
  happened all the same. Not changed: see below.

**Not settled.**

- **A scripted player is not a person**, four premises are not every story, and one
  narrator was played. The owner's next story is the test.
- **The owner's own story has now been seen, and it points somewhere else.** Everything
  above was found in stories played here. `paracosm story pack` sends one of the maker's
  own stories whole: every scene as read, and behind each what the referee ruled, whether
  it counted as a step, and how code steered the scene (`steered` in `game/pacing.py`).
  The owner sent the story they had complained of: twenty moves, played on the version
  before any of the above, three of them typed. The same reader, shown only what the
  player read, found 17 breaks in 20 moves (0.85 a move, one of the worst kind), which is
  where the stories played here stood before the changes. What the journal behind it
  adds: **the breaks stand at the chapters' turns, and not at the typed moves.** A step
  was counted for the lead-up to a thing (looking over the way in; a door that opened),
  and the scene after did the thing itself in a clause. One scene was asked to tell a
  move's outcome, close a chapter somewhere else and open the next. The last decision
  was staged in the scene that took the last step. That is the next change, and it is
  not in this one.
- **People carry two or three details that come back in every scene** (the reader counted
  one thirteen times in one story). The rule against describing someone twice is there and
  is not enough.
- **A swept scene sometimes remarked on what was not done** ("your planned descent has
  been made for you") where it should show it. It is now asked to show it; not read since.
- **A player who never chooses still gets an ending.** After five comebacks the next move
  is the answer, whatever it is, and the ending tells it as something that came about
  without them. One story in the last four ended so.
  Five was put to the owner beside three and no limit (Review 10, 24 December), and five
  it stays: a tap answers at once, and a player who never chooses still reaches an ending.
- **A third way at the last decision is played, and the ending is still one of the
  plan's.** A story's endings are written with its plan, and are what a passport counts.
  A player who answers the last choice with an idea of their own is given the scenes for
  it, and then one of those endings. Whether a story should be able to end a way its plan
  did not foresee is a larger question than this day's.
- **A narrator marks almost every choice it offers as a step**, so a tapping player moves
  a chapter on with nearly every success. A typed move now counts the same. Whether that
  is too easy for both is not looked at here.
- **Plans repeat names from one story to the next**, and a story set under water did not
  settle what was under it. Both are the plan writer's, and untouched here.
- A story now runs to its planned length. For anyone used to twelve turns, that is longer.

### A step is counted for the doing of it (24 Dec)

The owner's own story, once it could be opened, pointed away from typed moves and at the
turns of its chapters. The four stories the cold reader had just read (0.41 breaks a
move) had the same fault, and their own records showed the cause.

| The line under the scene said | The player had |
| --- | --- |
| One more key to a door, of two | Listened at a grille, and asked a question |
| A floor reached, and the chapter turned | Dropped into the shaft at its foot |
| A rooftop reached: "Done" | Traced a route on a sheet of paper |
| A breach held, of two | Compared two thumbprints |

Each time the scene after had to make the line true, and did the thing itself in a
sentence: a shaft climbed, a vault opened, an assault thrown back. All ten of that
reading's worst finds stood on such a scene.

**Why.** The referee was doing as it had been told: a typed move that is one of the
offered choices in the player's own words is ruled as that choice, with whatever the
choice would move on. It was the narrator that had marked the choices. Told to "mark
every choice that would plausibly earn a step", it marked more than half of everything
it offered (54 of 92 in one story), listening, watching and asking among them. A player
who tapped was counted the same way.

**What changed.**

- **A choice is marked only when taking it is the doing of one counted thing**
  (`prompts/narrator.md`). The narrator asks of each: if this works, will the next scene
  show that one thing done, so that the count may fairly go up by one? Getting nearer,
  listening, asking the way and getting ready are offered unmarked. Every scene still
  offers at least one real step, and brings one within a single act where none is.
- **A step belongs to the move that finishes it** (`prompts/referee.md`). Typed words
  that take only the beginning of a marked choice carry no step.
- **A scene whose move earned no step is told so** (`NO_STEP` in `game/narrator.py`), and
  shows none of the counted things found. This came second. With fewer moves counted,
  the narrator went on showing them found all the same, and the line under the scene,
  which had run ahead of the story, now ran behind it: a scene called something "the
  third sign" over a line that read "1 of 3".
- **A last moment that is taken counts what was done**, and no more (`EARNED` in
  `game/pacing.py`). The rest of the chapter's work used to be counted as done with it,
  and a line read "2 of 2" over a scene in which the second had just been lost.
- **A task that events closed reads "Out of your hands"**, where it read "Missed": the
  word stood under a scene in which events had just brought the hero to the very place
  the task named.
- **Typed words that turn a decision down are an answer** (`turns_down`, from the
  referee; `Check.refuses`). A tap on the way of refusing was always one. "I refuse him
  and hold course", typed where that very choice stood on a button, was ruled an action
  that settled nothing, and the decision came back three scenes running. The referee is
  also told that a decision is taken by doing it in any words, and that when a scene has
  put one, most actions are one side of it.
- The world's push, after two turns with nothing gained, hands over the next real step.
- **The count follows what the scene shows** (`count_shown` in `game/pacing.py`; "earned"
  in the narrator's answer). This came last, and it is what makes the others hold. What
  a move may earn is settled before its scene is written, by the mark on the choice that
  was tapped or by the referee for typed words. What the move then does is settled by
  the scene. However the marks are set, the two will sometimes disagree, and each way of
  disagreeing had been seen: the line ahead of the story, then the line behind it. So
  the narrator now says, with the scene, whether the hero's own action did one more of
  what an open objective counts, and code counts it: one step at most, for an action
  that worked, in an ordinary scene, where none was counted beforehand. Never for a
  question, a failure or something that could not be done.

**Read a fourth time.** Five stories on the first two of these changes (three typed,
one tapped, one short and mixed), by the same reader and the same bar.

| | Moves | Breaks found | A move | The worst kind |
| --- | --- | --- | --- | --- |
| Before (the third reading) | 87 | 36 | 0.41 | 2 |
| A step counted for the doing of it | 140 | 32 | 0.23 | 2 |

An act the story had built to, done in a sentence: seven before, two now. Of 51 typed
questions that cost nothing or succeeded, 50 were answered in full where they were asked.
Nobody laughed in the wrong place. Each story that had been told before read better than
its last telling.

It also **played worse at two points**, in the reader's words: the line under the scene,
and a choice of two answered with something else. The line was wrong more often than
before, now by saying too little (nine chapters of ten turned with their count short,
and in seven of those the scenes had shown more found than the line gave credit for).
And a typed answer to a decision was not always taken.

**Read a fifth time**, on two stories with a scene told when no step was earned and the
honest count at a last moment: 14 breaks in 62 moves, the same 0.23 a move, and none of
the worst kind. A typed answer at a decision was taken, no ending chose for its player,
and no line was flatly false. But the line still said too little: in 18 scenes of the 62
a move that had not been marked found, reached or finished a counted thing on a roll that
worked, and the count stayed where it was ("0 of 3" under three finds). Telling the
narrator to show no such thing had not stopped it, and should not have: those finds were
the player's own. That is what the last change above is for.

Three stories played on it: the tapped one ran 15 moves, every chapter finished by its
player, with nine steps counted, three of them because the scene showed the find (it had
run 21 moves under the first change and 29 under the second, with a "last chance" in
every chapter). The short one ran 11 moves, where it had run 18. The typed one ran 33,
with seven steps, two of them from the scene, and two last moments where it had had
three.

**Read a sixth time**, those three: 14 breaks in 58 moves, 0.24 a move, none of the worst
kind. Nothing was strung out. No choice was asked again once it was answered, "(last
chance)" came three times in 58 moves where it had come 17 times in 202, and the short
story ran the ten moves it promises. In the typed story the count followed the player:
no count rose for anything they had not typed.

Two faults are left, one each way. The count still stayed put under a find in 14
scenes: a question, which never counts, answered with two of the counted facts; a place
reached on the way to another. And in the two tapped stories five of fifteen rises were
for something the tap had not done: a button that only looks or goes nearer, marked as
a step, and the story finishing the job in a sentence to make the count true. Four of
those five were marks the narrator had put on the choice beforehand. The rule against
marking a lead-up is in its instructions, and is not always kept.

**What it costs.** The marks fell from more than half of what was offered to about two
in five, and one in five in the short story. A tapping player's story is as long as it
was. A typing player who goes straight at the goal is counted about as often as before
(six steps in 29 moves, where it was seven in 28). One who wanders is not: four steps in
38 moves and two in 34, where the same two stories had counted eight in 25 and eight in
23. Their questions used to move the count by accident. Now the step stays on offer,
scene after scene, until they take it or the chapter's time is up, and their stories ran
half as long again. Both of the reading's worst finds were endings that chose for a
player who had answered the last choice with something else seven times.

**Not settled.**

- **The line under a scene and the scene still disagree now and then, both ways**: about
  one scene in four shows more found than the line credits, and in a tapped story about
  one rise in three is for a lead-up the narrator had marked. Each was several times
  worse a day ago. What would close it is the narrator's marks, which no rule has yet
  made exact, or counting only from the scene and never beforehand, which is a larger
  change to how a chapter knows it is done.
- **A question can be answered with a counted thing and is never counted.** A question
  costs no turn and no roll: counting it would let a chapter be asked through for
  nothing. Not counting it leaves the line behind the story. Open.
- **Whether a count that moves only for the doing is what a typing player wants.** It is
  honest, and the story no longer does their work for them. A player who explores
  instead may see "1 of 3", "(last chance)", and the chapter turn. The owner's next
  story is the test, and it is one of the questions put to them.
- **"(last chance)" is ignored.** Eleven times in five stories; twice the player used the
  move for what the label is about. A person may heed it where a scripted player did not.
- **A short story ran to 18 moves** where about ten are promised: three last moments and
  six moves at two decisions the player answered in their own words. The last of those
  should now be taken the first time.
- **A scene still gathers people from wherever they were** when a decision needs them: a
  rooftop on which everyone was already waiting.

### A story of the maker's own, read by six readers (24 Dec)

The maker described a story of their own, played its 34 turns in a chat with 11 moves in
their own words, to see whether it would hold together under them, and sent its pack.
Six readers went over it at once, each with one job and none seeing another's work: every
typed move against how it was ruled and told; people, things, places and the hour, scene
by scene; every picture and twelve frames of each clip, looked at; chapters, counts,
dice and the game's own repairs; the game's written rules against what it did; and the
reader who has read 27 other stories on one bar.

It was played on the build from before the evening's three pushes.

| Measure | Result |
| --- | --- |
| The cold reader's findings | 11 in 34 moves, 0.32 a move: none of the worst kind, 6 clear. Eleventh of 28 stories. Stories on the same build ran 0.41 with two of the worst kind |
| Breaks in continuity, on a stricter count | 42 in 34 scenes: 2 major, 15 clear, 25 minor |
| Where they fall | 1.55 a scene after a typed move, 1.09 after a tap, 1.80 where a chapter turns |
| Typed moves | 11: 3 held, 6 partly, 2 broke |
| Changes of the count under a scene | 13: the scene shows the thing done 9 times, partly 2, not at all 2 |

**It held as an outline and not scene to scene.** One night, one cast whose looks never
changed, a clock that only ran down, and the ending the two decisions earn. What broke,
by cause:

| What was seen | Why | Now |
| --- | --- | --- |
| The story's villain was moved three times to where he could not be, each time where a chapter turned: gone between two sentences, one move after agreeing to go with the hero on a roll that worked; in one place and then arriving from another a scene later; away past the people holding him, with a captive the story had never shown. Both of the story's worst breaks | A plan's way out of a chapter is written before anything is played, and was handed to the narrator as the thing to tell | The narrator is told it is where the story must come to, and to get there from where the scene's people stand, on the page: whoever it needs elsewhere is shown going, nobody is in two places, nothing comes into it that the story has not shown, and what the hero's action has just won is kept (`FROM_HERE`, `OPENS_FROM_HERE` in `pacing.py`) |
| Something drove off with nobody to drive it, and no driver was ever found | The plan's push, for a stalled story, was handed over the same way | The same holds for what the world does (`BY_WHAT_IS_THERE`) |
| One thing in four places, another lost twice, a third in three hands and then never mentioned, a man met and then a stranger | The narrator was shown the last scene and a sentence for each one before it, and nothing that said where anybody was | It keeps a note of its own, carried from scene to scene: where each person is, who holds what, who is hurt or waiting (`whereabouts`). No player is sent it |
| The game's note of a scene said more than the scene, and later scenes built on it: a question "answered" in the note and nowhere on the page | The narrator writes the note | It is told the note says nothing the telling does not show |
| Twice the scene put the very thing the move was for in the hero's hands and their pack refused it | A thing was kept only on a roll that worked, and a lead the world hands over has no roll | A thing is kept when the action that took it worked, rolled or not. A question takes nothing, and neither does what could not be done |
| Two hours fell off the clock in four turns at one spot | The clock runs on with the turns, and the scene was never told when it had moved | It is told, and shows the time gone in a clause (`TIME_SHOWN`) |
| A plain typed answer to a decision was played out and the decision put again, twice | The referee ruled it an action | Changed earlier the same day (a typed refusal is an answer). Put to today's referee again, the maker's first line is ruled a refusal of the decision. The second was ruled impossible, for want of the thing it spoke of using, and lost its answer: now a no said by a way that cannot work is a no all the same |
| A pass typed in plain words was ruled as charming someone, and finding out what was at a place as asking one man there | The referee words a move as a button would, and tidied it | It keeps the player's own verb, names nobody and nowhere they did not, and makes no move milder than it was typed |
| A refusal of a decision three chapters off was read into a move that had nothing to do with it | The referee is shown every open decision | Only a decision the scene has put (a choice under it carries the flag) can be turned down |
| A question about the game, typed after "Occ:", was answered "I only run games" | One letter off "ooc:", it went to the referee as a move and was ruled out of scope | A slip of a letter is still a line to the game. Asked with nothing before it, such a question is ruled as about the game, and answered. It is no move and spends no turn |
| A hero made while a story was open was "yours now, in any story", and was never asked about | A story keeps the hero it began with, and nothing said so | It says so, and how to play the story as the new one |

**Put to the real referee again** (the maker's eleven typed lines, each against the scene
it answered, rebuilt from the pack): the first answer to the decision is ruled a refusal
of it; the question about the game is ruled as one; a pass stays a pass;
nothing is turned down that was not put. About a fifth of a cent.

**Two stories played after the changes, by a player who presses on them.** A described
detective story at the short length and The Glass Ledger at full length, on real models:
nearly every move typed, each decision answered in the player's own words, plans tried
that no button offers (58 cents). The same cold reader, on the same bar:

| Measure | The maker's story, before | The two stories, after |
| --- | --- | --- |
| Typed moves taken as typed | 6 of 11 | 11 of 12 and 17 of 21, none made milder |
| A decision put again after it had been answered | Twice | Never |
| Where a chapter turned: someone in two places, gone between two sentences, or arriving from nowhere | Three times, at three turns | None, at four turns |
| Changes of the count under a scene that the scene shows done | 9 of 13 | 5 of 5 and 6 of 8 |
| Typed questions answered where they were asked | Not counted | 6 of 6 and 11 of 13 |
| Findings a move | 0.32 | 0.33 and 0.43 |

The narrator wrote its note of where things are in all 33 scenes. The faults the six
readers found are gone from where they were found, and the findings a move did not fall,
because the same fault has moved to the one place the change did not reach:

- **The last scene is still laid over the story as written.** It is told "everyone it
  names is there", and five people were set down where the player's moves had not left
  them: someone the hero had kept out of harm's way on a roll that worked was in the
  villain's hands, and three people stood on a roof ahead of a hero who had barred the
  only stair behind her. The short story's one finding of the worst kind is this.
- **An ending kept its sketch against what the player had just done.** A bargain typed at
  the last moment, on a roll that worked, was struck on the page and then undone in a
  sentence so that the hero held what the sketch said they would hold.
- **A yes that came with a condition was not taken as an answer** ("the deal is on, but
  on these terms"): it was rolled as a bargain and the decision put a third time. The
  referee is now told that an answer with a condition, or with its terms changed, is
  still an answer when it says yes or no. Put to the real referee again three times,
  the same line took the decision all three.
- **"(last chance)" was once said of a step the hero had already done**, and one paper
  was pocketed by one man and then found under a wiper.

The second reader, on the stricter count of breaks, found the same: 0.92 and 0.81 a
scene against the first story's 1.24, with major and clear breaks together at 0.33 and
0.14 a scene against 0.50, nobody misplaced at any chapter turn, and five people placed
with no account in or just before the two last scenes.

**The last scene, the ending and a thing carried off, changed for it.**

| What was seen | Why | Now |
| --- | --- | --- |
| Five people set down in two last scenes where the player's moves had not left them | A staged scene was told "Everyone it names is there", and was handed the plan's words for it as written | Who is in it is who the story left there: anyone else is shown arriving, is heard from where they are, or has no part in it (`WHO_IS_THERE`). The plan's words for a last scene, and for a decision put early, are handed over to be staged from where the scene's people stand (`STAGED_FROM_HERE`). A question asked there does not stage it afresh |
| An ending kept its sketch against a bargain the player had just struck | The sketch was handed over as written | It gives way to what was played, and takes nothing back from the hero to make it fit (`AS_PLAYED`) |
| A paper one man had pocketed was found a scene later where he had been, and turned the chapter | The narrator's note let go of it, and the next scene's choice offered it as "discarded": a label brought into reach what the page had carried off | A thing carried off stays in the note, with who has it. A choice reaches only for what the narration above it shows |

**The same two stories, played again** (65 cents), and read by the same two readers:

| Measure | The maker's story | First round | Second round |
| --- | --- | --- | --- |
| Breaks a scene, on the stricter count | 1.24 | 0.92 and 0.81 | 0.64 and 0.48 |
| Major and clear breaks a scene | 0.50 | 0.33 and 0.14 | 0.14 and 0.10 |
| Breaks of the worst kind, on that count | 2 | 2 and 0 | 0 and 0 |
| The cold reader's findings a move | 0.32 | 0.33 and 0.43 | 0.21 and 0.21 |
| Typed moves taken as typed | 6 of 11 | 11 of 12 and 17 of 21 | 14 of 14 and 25 of 29 |
| A decision asked again after it had been answered | Twice | Never | Never |
| People placed with no account at a chapter's turn or in the last scene | The villain, three times | 5, all in the last scenes | None |

The cold reader, of the short one: "the first of the thirty-two in which a pressing
player gets through with nothing taken, softened or undone." Of the long one: it holds
for twenty-eight of its twenty-nine moves, its last scene "for the first time, staged
from where the story stood". They stand sixth and eighth of the thirty-two stories read
on that bar, where the first round stood fourteenth and eighteenth.

What is left, by the two readers' own lists: a clock whose lines in the telling do not
agree with each other (an hour named twice, a deadline that arrives before its hour),
one thread of nine scenes that came to nothing, one line given to the wrong speaker at
a climax, a line under a scene that read "Out of your hands" for a place the hero was
standing in, and one ending, which both readers put first.

**The ending, and a typed answer read twice.** At the last decision of the second story
the player handed the thing over whole. The referee marked the move as breaking it, and
the story closed on the ending for a thing broken. The narrator, told that what the hero
did stands, kept the hand-over and had someone else do the breaking: every rule was
followed, and the player's last decision was reversed. Put to the same referee twelve
more times, on the instructions as they were that morning and as they are now, the line
was read rightly eleven times and as no answer once, and never backwards. A slip, of
one inexpensive model, at the one moment that decides how a story ends.

| Now (`Engine._read_twice`) | |
| --- | --- |
| Which moves | A typed move whose ruling takes or turns down a choice the story tracks. A tap is never read: it is what it says |
| Who reads it again | The next model in the referee's chain, from another vendor, asked the same question |
| It reads the same side, or cannot be asked | The first reading stands |
| It reads the other side | Nothing is decided for the player. The move is played for what it does, the decision is still theirs to make, and the maker's log has `turn.decision_unclear` |
| It sees no answer in the move (it did, one time in five, on that line) | The first is asked once more, and its reading stands only if it gives it again |
| What it costs | About a second, and a fiftieth of a cent, on the two to four turns of a story that answer a decision in typed words |

A mark beside the way of refusing, in the list of choices the referee is shown, was
tried and made it worse (right three times in six and no answer the other three, where
it had been right six in six), and is not used.

**What the two readers' lists left, looked at one by one (25 December 2026).** Each was
put back to the real models before anything was changed, on the very scene it was found
in (11 cents in all). Two fixes that looked right were built, tried, and taken out again.

| Left over | What trying it showed | Now |
| --- | --- | --- |
| "Out of your hands" under a scene in the place the task named, after a last chance the reader took to have been used | The task was to get into a place. The move handed something to a companion and told them to go in first: it did not say the hero went in. Put to both referees again, each ruled it as none of the chapter's work: the second six times in six, the first four in six. With today's wording both count a move that plainly goes in every time, and never a move that does something else. The referees were not wrong, and they agree | Nothing of the ruling is changed. The line was the fault: it now reads **"Overtaken by events: ..."**, which says what closed the task and nothing of how it came out |
| The same, tried two ways | A second referee to read a last-chance move the first saw nothing in: it would not have counted this one (0 of 6). A looser rule at a last moment ("or plainly sets about it"): the cheaper referee then counted a move in which the hero says they stay outside (2 of 4), which would have put them inside against their own words | Neither is in the game |
| The thing a clock counts down to, told two hours early (a gavel fell in a chapter its plan had named for it; the line under the scene counted down to it for eight scenes more) | A standing rule in the narrator's instructions changed nothing: told early in 2 tellings of 4 with it and 2 of 4 without. Said on the clock's own line in each turn's question ("That has not happened: nothing in this scene shows it happen, or says that it has"), it was told early in none of 6 | On the clock's line, while any time is left (`clock_line` in `game/narrator.py`). The standing rule is not kept |
| "(last chance)" beside a count of 1 of 2, under a scene in which the hero held both | One move had found both things, and a move earns one step | Not changed. Letting a scene's own telling raise the count by more than one is the door the count once ran ahead through |
| A thread of nine scenes that came to nothing; one line in the wrong mouth at a climax | Each once, in 43 moves | Not changed: nothing in them points at a rule |

**Not changed, and why.**

- **A scene still closes one chapter and opens the next in a single telling.** It has the
  room for it (it is told how much), and splitting it in two would add a turn to every
  chapter of every story.
- **Someone the hero has dealt with, but never by name, is not in the list of people
  met.** The narrator's own note now carries them from scene to scene. The list is what a
  player is shown, and it shows nobody they could not name.
- **"Needed 6, rolled 4: it works, only just"** reads to one reader as a miss that works.
  The number is what a clean success needs, and a near miss works at a cost: the words
  were the maker's choice (Review 7), and are left.
- **Thirteen turns marking time**, nine of them beside two vans. What makes a chapter
  drag is a count that will not move for what the player does, and the day's earlier
  changes are aimed at that.


One Epic arc change and one set of factions were asked of the real models on 12 Dec.

- The first try told the opening where the arc sat but not how the last arc ended, and
  the model invented an ending that contradicted it. The frame now carries the earlier
  arcs' lines, and the second try opened from the ending that was actually reached.
- A planner on the cheaper chain titled its chapters "Chapter Two: The Whelping Shoal".
  The game numbers chapters itself, so a number in front of a title is now removed.
- The factions came back usable on the first try once the prompt asked for "to …".

### A story built from an idea its player never saw (25 Dec)

The maker tapped "Surprise me", played two moves, and said the story was "particularly
lacking in structure and cohesion" and unplayable. The story's plan was sound: six
chapters, their people and places, a finale and its endings. What was wrong was in what
the player was shown, and none of it is special to a surprise: a story built from a
player's own description goes the same way.

| What the player met | Why | What changed |
| --- | --- | --- |
| A first scene that began in the middle of its own events, under a goal about things nobody had been told of | "Surprise me" builds a story from one of the game's own one-line ideas, and the player never sees the idea. A story from the shelf has said what it is on its card. A built one said nothing before its first scene, and its goal was worded from the idea | The opening is asked for a **premise**: two sentences in the second person, who they are, where, and what has happened to bring them here, with nothing the hero does not know yet. It is shown under the story's name before the first scene, in a chat and in the app. The goal is asked for in words the hero would use as the story opens. A built story with no premise (an older one) says its one line of description there |
| A button for the very thing the scene had just shown done | Where a narrator marks none of its choices as a step toward the goal, code adds one from the plan. A plan gave an objective one such action, which is right for its first step, and code offered it at every step | A plan gives an action for **each step** of an objective of several (`leads`). Code offers the one for the step that comes next, counts a step that this very scene shows done, and passes over an action the hero has already been at (below) |
| A note of two sentences, written in capitals, parted between them into two paragraphs | A long scene is broken in two where a sentence ends nearest its middle | Words in capitals straight after words in capitals are one piece of writing, and the break goes elsewhere |
| The same surprise could come round again | The idea was drawn afresh each time, from eight | Sixteen ideas, and a table is given one it has not had until it has had them all |

**The way on that code adds, measured.** Over 910 scenes of 43 stories played on real
models before the change, code added a way on in 46. In 32 of those a step of that
objective had already been taken, so the action offered was the one for a step behind
the hero.

**A chapter's steps are counted, not told apart.** A player takes them in any order, so
"the action for the next step" by count can be one they have just taken. It happened in
the first stories played after the change: a player whose first tap took a chapter's
second step was told, as the thing to try typing next, to do what they had just done.
So a story remembers the words of each move of the chapter being played
(`CampaignState.tried`, the newest twelve, forgotten when the chapter turns), and an
action is passed over where a move named all of the thing it is at: "Check the loose
stair tread behind you" has been at "Check the loose stair tread". One word is too
little to tell a thing by ("the hatch" is in "Find the hatch key"), so a thing of one
word wants the same verb too. Over those 46 scenes, where players typed their moves in
sentences, the rule matched nothing, so it would have passed over no action wrongly
there; it matched the two cases met in tapped play.

**Played on real models after the change** (fourteen stories from the game's own ideas,
95 cents): nine openings alone, a short story played for seven moves, two stories of six
chapters played for ten, and two short stories played to their endings in 12 and 10
moves. Every one opened under its name with a premise that said who the player was and
what had happened. In the two stories played before the last two fixes, code added a
button in four scenes of seventeen, and two of the four were stale (the two faults fixed
above). In the three
played after, it added one in a single scene of thirty-two, and that one named
something the hero had not yet done.

**What it did not settle.**

- A narrator still offers, now and then, two or three choices that are ways of looking
  at one thing, or a button for something its scene has not mentioned. That is the
  narrator's own writing, and it is measured by the nightly check, not mended in code.
- An opening's goal can still say more than its premise has. Of the first three openings
  asked for on the final examples, one goal named a thing its premise had not. A sentence
  was added for that ("It names nothing that the premise and the opening scene have not
  named"), and the four openings asked for after it named only what their premises had.
  Four is not many.
- These were scripted players who tap. Nobody has played a surprise through as a person
  since the change.
- The everyday narrator returns a scene with no choices more often than was known. In the
  one scene used on 26 December to word the saying for the dark (a hero feeling along
  the shelves of an unlit cellar, as a story opens), it did so 8 to 16 times in every 60,
  on the old instructions as on the new. The second model is then asked, so the player
  still gets a scene, later and at a little more cost. Whether other scenes go the same
  way, and whether asking for at least two choices in the scene's form would stop it, is
  not looked into.

**Review 12, the same day.** Three things this run showed were the maker's to decide.

- **A keepsake goes into every new story, as before.** The newest one is put in the new
  hero's pack whatever the world, and the line under the first scene says which story it
  came from.
- **A slow turn is left to finish.** In the maker's three long packed stories, 4 turns of
  77 took 24 to 28 seconds where 7 to 8 is usual, each on a slow host of the premium
  narrator. The 20-second limit is a limit on waiting for the next of an answer, not on
  the whole of it, so a call that is still arriving is not cut off. Racing a second
  narrator, or stopping at 20 seconds, were both turned down.
- **The grue gives way to something of the game's own: loose endings.** The grue is a
  creature from another game, kept by the classic edition's Game Master, and it turned
  up in a real scene. Three first drafts were turned down: they had nothing of the brand
  in them. What was chosen, on 26 December, is made of the promise ("Many endings. Find
  yours."): in the dark, with no light, there are loose endings about, and one may find
  the hero first. How it is said, and what the real narrators made of it, is in
  [BRAND.md](BRAND.md) under "What is in the dark".

## Not built

- **A map for a story whose picture failed.** A story asks for its own map once. If the
  picture service is away at that moment the story has its marks and its count, and
  the list of places where the picture would be; it does not ask again.
- **A sequel at a table.** "Continue this story" and the long forms are for a player's
  own chat. A table's story ends, and the table tells another.
- **Choosing a long form for a starter world.** The eight starter worlds have plans of
  three chapters. A Feature, an Epic or a world without end begins from a world the
  player describes.
- **Timing the full-length story with a person.** Twenty-four turns was set to come out at
  about thirty minutes. A scripted player finished in 14 to 19 turns; how long a person
  takes over them is still to be seen.
