# Stepping inside: how a scene works

When a story ends, its player can step inside its last place: a minute of walking,
looking about and acting in it, in a browser. Nothing seen there changes the story.

A scene is run by a video vendor (Reactor) that bills by the second, so it is the one
thing in the game where somebody else's meter is running. The design follows from that:
**every part of a scene's life is the engine's to decide.** The page that shows it
decides nothing.

What the vendors' own pages say, and what was run for real, is in
[`docs/research/2026-12-14-step-inside.md`](../research/2026-12-14-step-inside.md) (the
first build) and
[`docs/research/2026-12-15-scene-models.md`](../research/2026-12-15-scene-models.md) (every
model put to the test, and the one chosen).

**The walked scene's model was retired by the vendor on 27 December 2026**, and a scene
on it can no longer be started. What follows about walking describes that scene as it was
built. The game now notices a retired model, says so, and stops offering its scene ("The
rules, and where each is held"). The directed last act runs on a model of its own, which
the vendor still serves. What each of the vendor's models can do today, set against what
the game uses, is in
[`docs/research/2026-12-28-scene-model-api.md`](../research/2026-12-28-scene-model-api.md).

It ships switched off: `paracosm walks on` opens it.

## Being rebuilt: the story's last act (25 December 2026)

What follows this section describes the scene as it is built today. The maker tried it
at the end of a story of their own, and was asked what they saw and what they had hoped
for (an interview, 25 December). It is being rebuilt to their answers, a step at a time.

| Asked | Answered |
| --- | --- |
| What was wrong with it, the dead button aside? | Nothing to do. Hard to control. It ended before anything happened. (It did look like the story: that was not chosen.) |
| What did you hope to do there? | "Do the last thing myself": the story's final act, with your own hands |
| Which kind of scene is closer to that? | "Tell it, and watch it happen": the directing kind, where you tap one of the story's own acts and the scene shows your hero doing it. No steering |
| When should you step inside? | "At the last decision": the scene opens when the story puts its final choice, each side of the choice is a button in it, tapping one shows it happen and is the answer, and the ending is then told. The usual buttons stay for when it will not load |
| Should you be able to type what you do there? | Buttons only. Typing is kept for later, "when the tech is perfected" |

What that changes:

| | Today | Being built |
| --- | --- | --- |
| The model | HappyOyster Adventure: a world walked with two sticks | HappyOyster Directing (`reactor/happy-oyster-director`), the same maker's other kind, through the same reseller and the same kit on the page: a world steered by sentences |
| What the player does | Walks, looks, and presses the world's own moves | Taps one of the story's own acts. The page sends the scene a sentence for it, and the scene shows it |
| When | After the story has ended. Nothing seen there changes it | At the story's last decision. The tap is the answer to it |
| What decides the story | Nothing in the scene | The button that was tapped, which the page tells the game: never what the picture showed, which the game cannot see. A scene that drops mid-act has still been answered; one that never opened has decided nothing |
| How it ends | When its minute is up | A few seconds after the act has played |

**Steps.** A directed scene the maker can try by itself, with a ready-made moment and two
acts (`paracosm walks try act`), so that how it feels is known before a story is built on
it: the last scene was built without anyone seeing one. **That step is built** (25
December), and is the first section below. Then the story's last decision: **built too**,
behind a setting that is off, and the second section below. Then money, limits and the
daily count for the new model: **done** (a scene is booked at its own model's price, the
daily check is kept for each model, the maker's commands speak of the scene stories are
given, and `paracosm econ` counts a scene at what that scene costs). Left: the drill,
which still runs scenes of the walked kind only. It waits for the maker's first real
try, since what that shows may change how a tap is taken.

**Not known until it is tried on a phone:** whether the moment waits for the tap, how
soon after a tap the scene shows the act, how closely it follows the sentence, and how
long an act should be left to play.

## A directed scene, for the maker to try (25 December 2026)

`paracosm walks try act` opens one. Stories keep the scene they have: the directed scene
runs on its own model (`[walk.act]` in `config/media.toml`), and a scene knows which
model it was made for. **Nothing of it has been seen to play.** It was built from the
vendor's own pages and its published list of commands, and everything below was run
against stand-ins.

**What the model is.** HappyOyster Directing builds a place once, from one paragraph and
one picture, as the world model does. The picture is the scene's first frame as it
stands. Then it plays by itself, and takes a sentence at a time for what happens next.
Its maker says it turns whatever it is told into a story of several acts, and that to
keep the authorship the script is written into the paragraph, with the seconds it covers.

**What it is told** (`Moment` in `media/walk_scene.py`):

| Part | Who writes it | The test moment's |
| --- | --- | --- |
| The style, the hero by their look, how they stand | The place's own words | "A young woman … in a long grey wool coat … stands on the plank floor of an open timber bell tower with both hands closed on the thick bell rope" |
| Who and what is with them: everything an act speaks of | The place's own words | The bell above her, the crowd in the square |
| What moves by itself while it waits: small things only | The place's own words | Chimney smoke, drops from the bell's rim, her breath |
| **The wait** | Code, in the maker's own form | "From 0 to 180 seconds, the woman in the grey coat stays in place, waiting, and everyone else stays where they are, watching." |
| The light | The place's own words | |
| **The camera** | Code | "The camera holds one fixed, steady frame with everyone whole in it." |

It is asked for with a steady camera (`layout = "Stable"`), an ordinary telling
(`narrative = "Normal"`) and at 720p. The test moment's picture was drawn for it by the
game's own painter, and its words say what that picture shows and nothing it does not.

**An act** is a button's words and one sentence, in the maker's rule of one actor, one
action and one outcome: "Ring the bell" sends "The woman in the grey coat hauls down hard
on the rope with both hands: the great bronze bell swings wide and rings, and the
meltwater along its rim flies off in a bright spray." The hero is named in every act as
the opening paragraph named them.

**What the player sees.** The page is the world's page, with no sticks and no clock. Once
the picture is open it shows what the moment asks ("The rope is in your hands. Ring the
bell, or leave it silent?") and a large button for each act. After a tap the buttons go,
the chosen act is named, and the scene is left to play it. Then: "You chose: Ring the
bell."

**A tap, in order.**

1. The page tells the game which act was tapped (`POST /v1/walk/act`, by its place in the
   list). The first one told is the one that stands; a second is answered with the first.
2. The game writes it down and gives the scene as long as an act takes to play.
3. Only then does the page tell the scene, in the sentence of the act that stands. The
   picture goes from the model's maker straight to the page, so the page is the only one
   that can tell the scene anything.

So what the game goes by is the tap, and never the picture. A page that was tampered
with could send the scene other words under its own token, which reaches that one scene:
the vendor's own checker stands behind that, and nothing shown there is taken for
anything.

**Time.** All of it is the game's to decide, and all of it is a first guess.

| | Seconds | |
| --- | --- | --- |
| Building | about 30 to 45 | On the vendor's clock, and billed |
| The moment waits for a tap | 45 at most (`wait_seconds`) | Then it ends with nothing chosen |
| An act plays | 20 (`act_seconds`) | From the tap. The model takes a sentence in at its next four seconds of picture |

**Money.** The directing model is listed at $0.035 a second (the world model: $0.0278).
The vendor's listed price is read for each model and kept apart, and a scene is booked at
the price of the model it ran on. A try costs about $2.80 if an act is tapped after a
quarter of a minute, and $3.85 at most. The day's limit lets one in only if its longest
possible run fits.

**What the maker reads afterwards** (`paracosm walks`): "played. 62 seconds at the
vendor, $2.17. Act 1 was tapped, 9 seconds in." A sentence the scene would not take is
said with the vendor's own code for why.

**Not built yet.** Any of this in a story: a game set to run directed scenes throughout
offers nobody one. Being paid for by a player. A writer that stages a moment from a
story.

**What to look for in a try.**

- Does she wait? If she rings the bell, or walks off, before a tap, the wait is not held
  by its words. One command has the model's own pause hold it instead:
  `paracosm set scenes.hold pause` ("The model's own pause, held ready", below).
- How long after the tap does she move? If it is more than a few seconds, the act needs
  longer than twenty to play.
- Does she do what the button said, and only that?
- Is it her, and the place in the picture, all the way through?

## At a story's last decision (25 December 2026)

Built, and switched off: `paracosm set scenes.at decision` turns it on, and
`paracosm set scenes.at ending` goes back. It is for after the maker has tried a directed
scene and likes it. **It has not been seen to play either.** Its staging was run for real
once (below); the scene itself was not.

**What a player meets.**

1. A story comes to its last decision, and puts its choices as ever. Under them, for a
   player who has a scene to spend, in a story of their own: **Step inside**.
2. "The moment is being set for you to step into: about a minute." The choices stay
   where they are, and answering there is still an answer.
3. "The moment is set. Step inside and do it yourself: it opens once, in your browser,
   and the act you tap there is your answer."
4. The page builds the scene (half a minute), and then shows what the story asks and a
   button for each of its choices, in the story's own words.
5. The tap is the answer. The scene shows the hero doing it, and the story goes on in
   the chat or the app, where the ending is told as ever.

**Who decides what.**

| | |
| --- | --- |
| What the acts are | The story's own choices, as that turn put them. A button reads the story's words, never the writer's |
| What the scene is told for each | One sentence by the top writer, checked: it must say who acts, by the words the opening gave the hero; names are given their looks, as in every picture; the hard lines hold |
| What the game plays | The choice whose button was tapped: handed to the story's own table as a tap under that turn, through the same steps as a tap in the chat. The picture decides nothing |
| Which answer counts | Whichever comes first, in the chat or in the scene. A scene whose story was answered meanwhile is not entered, and a tap in it plays nothing: "This moment has been answered in the game". While a move made in the chat waits to be told (its telling failed: "Try again"), the scene takes no tap and a moment is not stepped into: that move is finished first, and is the answer if it was one |
| When the story moves without being answered (a question asked at the decision) | The decision is put again as a new turn, and it is the same decision: its choices are known by what they settle that the story tracks, and the others by their words (one other choice is the way of refusing, however worded). A moment that is being staged, waiting, or open follows it: nothing is staged twice, a scene that is open stays open, and a button plays the choice it reads, wherever that choice now stands |
| When the story puts another decision | A moment made for the earlier one is let go, and the moment is staged as it stands when asked for |
| A story put aside for another at its table, or branched | Its moment is let go, and a scene that is open is ended: a tap is played in the story a table is telling, so a scene waits only on that one. The page is told the story was put aside. Come back to, the story has "Step inside" under its decision again, and the moment is set from what was written and drawn for it before |
| A moment its story has gone on from | Let go where the game next asks who has a scene to spend, and at the hourly sweep. It holds its player's scene no longer |
| How many | One for a story. After a scene has played, the button is not shown again |
| A scene left open while its story is answered in the chat | Ended at the game's next look (it looks every two seconds): there is nothing left to tap for, and every second is billed. Nothing is said of it |
| A scene that closes before the story has taken its tap (a busy table) | The tap is played when its turn comes. The scene never says that nothing was chosen |

**Staging.** Asked for, the game has the top writer turn what the player read into a
moment (`prompts/walk-act.md`): the hero, how they stand, who is there and where, what
moves while everyone waits, the light, the question as the story put it, and one sentence
for each choice. The writer is handed the story's record, the moment as it was told, the
choices, and how those the story has met look. It is never handed the plan behind the
story. The opening picture is drawn at the shape the model takes, from the story's own
faces where the player's plan keeps them (the hero's always, and the face of whoever
else its words plainly describe), and from words alone otherwise.

**Run for real, once** (25 December, 27 cents). One starter story was played on the real
models to its last decision, in 21 moves, and that decision was staged by the real
writer and the real painter. The writer's first answer passed every check. It placed
four people by their looks, each where the moment had them, put what each choice needs
in the hero's hands, and wrote one sentence for each choice: the hero, by the words the
opening gave her, one thing done, and what is seen of it. (Its words are not kept here:
they tell how that story ends.) The picture was drawn three ways:

| Drawn | What came |
| --- | --- |
| From words (5 cents) | Everyone whole in the frame. The hero was somebody else: a different face, coat and cap than the woman of the story's pictures |
| From the hero's face, asked for "everyone whole in a wide frame" (1 cent) | Unmistakably her, and close: cut at the knee, as her portrait has her |
| From her face, asked for "every figure … full length, head to feet, small in the frame" (1 cent) | Her, and every figure full length. This is how it is asked now |

In that last picture two things were not as written: one of the people was drawn a
generation younger than told, and the light was afternoon where dusk was asked. A
scene's first frame is the picture, so what the picture gets wrong the scene begins
wrong.

**What it costs.** Staging is about 7 cents (the writer about 6, the picture 1 to 5),
and nothing is taken for it. The scene is about $2.80, as above. A player's scene is
spent when its picture arrives, as any scene's is: so a moment that is opened and never
tapped has been spent, and the decision still waits in the chat.

**For the builder.** `paracosm story pack` carries a staged moment in `walk.json`, beside
what became of each try: its opening shot, the sentence for each choice, which act was
tapped and how many seconds in. So a scene that went wrong on the maker's machine can be
read here.

**Not built.** Staging ahead of time, so that the minute's wait is gone. A scene for
each decision where a finale puts two. Any of this in the drill.

## Read cold, the same day (25 December 2026)

An independent reader was given the day's change and nothing else, and found twelve
faults in it: nine proved by tests it wrote, three by reading. Each was checked against
the code before it was believed. All twelve were real, and each now has a test that
fails without its fix (`tests/test_walk_bound.py`). None of them could have touched a
player: stories do not offer this scene until the maker turns it on.

They come down to one thing the first build got wrong: **what binds a scene to its
story's decision.** It was "the same turn of the same story". A scene is now bound to
the decision itself, in the story its table is telling.

| What was found | Now |
| --- | --- |
| A moment staged and then answered in the chat stayed "ready" for a week, and held its player's scene: at their next story's decision the button was not there | A moment its story has gone on from is let go wherever the game next asks who has a scene to spend, and at the hourly sweep |
| A scene's tap was played in whatever story its table was telling. With the story put aside for another, the scene opened, was paid for, and its tap played nothing; with the story branched, the tap was played in the copy | A scene waits only on the story its table is telling. Put aside, its moment is let go and a scene that is open is ended; the page is told the story was put aside |
| A question typed in the chat ended a scene that was open and paid for, in silence; and anything typed in the minute a moment takes to stage dropped the staging, in silence | The same decision put again as a new turn is the same decision (told by what its choices settle): a moment being staged, waiting or open follows it |
| A hero whose name holds an ordinary word ("... the Bold", "Old ...", "The Wanderer") was refused every moment that could be written for them, at two calls to the top writer a try | A name is a name where it is written as one, with its capital. See below: this one went wider |
| A tap was written down and then handed to the story, and only the first call handed it: a game that stopped between the two had shown the act and lost the answer | At its first look after a start the game hands on every tap it holds for a decision that still waits. A tap taken in a scene's last instant is played though the scene has closed |
| With a chat tap's dice cast and its telling failed ("Try again"), the scene took a tap for another choice, showed that act, and the story told the first | A move made where the story is told has answered it from the moment its dice are cast |
| A tap that reached the game before the page's one word that its picture was there was refused as "over": the page left, and a scene its player was looking at was closed as one that never began | The tap is that word |
| Two ways a scene running at the vendor could be marked as gone, and then never ended and never booked: its story deleted under it with a tap arriving before the watcher's look; and a start landing in the instant a moment was being let go | Only a scene that has not been started is ever marked as gone. One that has is ended by the watcher, and booked |
| A game that stopped between writing a moment down and finishing the turn that asked for it left a moment nobody was staging: "on its way", at every tap, for an hour | The staging job has a name of its own, and is named again whenever a moment is found being staged: queued once, however often |
| The page said the decision was "still yours to answer" when the game had ended the scene because it was answered | The page is told why, in the game's own words |
| A directed scene's page still listened for a walked scene's keys, and sent them to a model that has none | It does not |
| Smaller: a last try ended by an answer said "would not start, three times over"; a failed moment's card said the story had gone on; a moment for sale was offered as "the last place, to walk around in"; a look at the story that failed kept a scene off the books | Each says what is true, or nothing; the booking no longer waits on the look |

**The one that went wider.** The fault with names was not in the scene's own checks
alone. The routine that takes names out of the words every picture and every clip is
asked for by had it too: any word of a name over two letters was taken for the person,
wherever it stood and however it was written. For a hero called "Brenna the Bold", each
"the" and each "bold" in a picture's sentence was replaced by how she looks ("the
<her look> old stone bridge"). A name, and a part of one, now stands for its person only
where it is written as a name is: as the story itself writes it, or with its capital. A
part never when it is one of the small words a name may hold ("the", "of").

One thing is kept as it was. What a name says its person is (a rank, an office, a
calling) stands for them in a picture's words however it is written: "a broad-shouldered
corporal" is Corporal Hask. The first form of the fix read by capitals alone and lost
that; measured the same day over 876 real picture sentences, 26 spoke of someone that way
and no other. The measure and the rule are in `docs/design/MEDIA.md`. In a moment's own
words a rank is not a name, and is left as written: it is how the hero is told there.

**Known, and left.** Whether the decision still waits is asked behind whatever the
story's table is doing, and the tap is handed to that table a moment later. A tap made
in the chat in the instant between the two is played, the scene's tap is then refused as
old, and the page has shown the other act. It takes two taps within a thousandth of a
second.

### Read again, the same day

The same reader was then given the fixes and asked whether they held. Ten of the twelve
did. Two were part done, and the fixes had brought in faults of their own. Each was
proved with the reader's own tests against the code before it was believed, and each now
has a test that fails without its fix. Still nothing a player could have met.

| What was found | Now |
| --- | --- |
| A telling that fails leaves a mark for the move it was making ("Try again"), and the mark was taken for an answer. It is left even where nothing was rolled, because the referee could not be reached, and where what waits is a question. A moment was let go, and a scene that was open and paid for was ended, with the story not moved at all | A move that waits to be told is neither an answer nor nothing. The scene and the moment are kept. No tap is taken in the scene until the move is told: whatever is done next where the story is told finishes that move, and is not played as itself. A moment is not stepped into meanwhile, and its page says to tap Try again first. A mark with nothing rolled behind it is no move |
| A decision put again was known by its choices' places and by what they settle. A narrator writes the other choices afresh each time. Put again in another order, the decision kept its scene, and a button played whatever stood at its old place | A choice is known by what it settles that the story tracks. One other choice beside those is the way of refusing, however it is worded. Several others are known only by their words, and must come back word for word. A tap plays the choice its button reads, wherever that choice now stands |
| A decision that tracks nothing was never the same decision twice, so a question still ended its scene. And the page was then told the story had been answered, where it was still waiting | Known by its words alone, it is the same decision when they come back. Where they do not, the page is told the story has moved |
| A moment let go because its story was put aside had no way back. Come back to, the story showed its decision with no button, and the game's own words pointed at one | The way in is offered wherever a decision's choices are shown again: a story come back to, a branch of one, LOOK. The moment is set again from what was written and drawn for it, so the writer is not paid twice |
| Under another decision of a story, while a scene of that story was open, the button was shown whenever the player had another scene to spend. It led nowhere. (The test of it passed on an empty purse) | Not shown |
| Taps handed on after a stop: only those of scenes still open, and a look that failed was never made again | Every tap held for a decision that still waits, at each of the first five looks after a start, until all have been handed on |
| A moment was still staged, and announced, for a story put aside in the minute its staging takes. And one let go while it was being staged could be brought back | Neither |
| Smaller: a tap that stood for the page's live word wiped what the page had last said of itself. A scene was marked as begun before the story was asked whether it still waited, so a tap that was then refused could spend it. A move held at a table was read without asking whose story it belonged to | Each put right |

**Also known, and left.** A question typed where the story is told while its scene is
open, answered by a narrator that puts two or more of the untracked choices in other
words, still ends the scene: its buttons no longer read choices that stand. It has then
been the story's scene, and what was spent on it stays spent. The page says the story
has moved. Whether such a scene should be given back is the maker's to decide.

And while a move waits to be told, a tap in a scene that is already open is turned down
without a word: the page puts its buttons back to be tapped again. (The page shows the
game's own words only when a scene is over.)

## More of what its model offers (28 December 2026)

The maker asked whether the scene model's API had been read closely enough to use all of
it. Read again, it had four things the directed scene left unused
([`docs/research/2026-12-28-scene-model-api.md`](../research/2026-12-28-scene-model-api.md)),
and the maker asked for all four in Review 14. **None of them has been seen or heard to
play**: each was built from the vendor's code as it is installed, and run against
stand-ins.

### Sound

**Who plays it.** Not the page. The vendor's kit plays a scene's sound through a player
of its own, which the page never sees, and hands the page's picture a stream with no
sound in it. So nothing about the picture says anything of the sound. (An earlier note of
this audit said the page "asks for silence" by creating its picture muted. That was
wrong: the mute is on a picture that carries no sound.)

**What a browser does.** It may keep a page silent until somebody has touched it. The
kit then asks again at the next click or touch anywhere on the page. It does not tell
the page which happened.

**What the page can know** (`app/src/lib/sound.ts`): whether a sound track came at all.
It watches the connections the browser opens while a scene is on the page. Each is made
by the browser's own constructor, exactly as it was asked for, with one listener added.
The watching begins before the page joins a scene and ends when it leaves.

**What the page can do:** turn the tracks that came off, and on again.

| The sound | The button | The game is told |
| --- | --- | --- |
| No sound track came | None | `sound=none` |
| One came, and nobody has touched the page since | "Tap for sound" | `sound=came` |
| One came, and the page was touched after it | "Sound on" | `sound=on` |
| Its player turned it off | "Sound off" | `sound=off` |

"Tap for sound" claims no more than the page knows. On a browser that let the sound play
at once it is heard already, and the button is one tap from saying so. A tap on an act
is such a tap: on a phone that kept the moment silent, the act is heard.

### When the scene showed the act

The model keeps a timeline of what it was told: each sentence with the seconds of the
scene's own picture in which it shows it. The page passes the last one on once an act
has been tapped (`shown=12-16`, or `shown=?` for a sentence it took and named no time
for). Set beside when the tap came, it says how long the act took to be shown, which was
going to be judged by eye.

With the seconds goes the model's own word for how that sentence stands, as the page
last heard it (`mark=executed`). The model's maker lists such words for its newer world
model and says only that older models "retain their existing instruction states", so
for this kind of scene they are not known. The word is carried as it came, in small
letters, and said to the maker as the model's word. Nothing is decided by it. The first
real scene will show what the words are; if one of them plainly means "not done", the
page can then say so to a player honestly, as it does for a sentence the scene refused.

**What the maker reads afterwards** (`paracosm walks`): "played. 62 seconds at the
vendor, $2.17. Act 1 was tapped, 9 seconds in. The scene showed it from 12 to 16 seconds
of its own picture. The model's last word on that sentence was "executed". It had sound."

Both ride in the page's count of what its buttons did, as a last part with its own few
forms (`NOTES` in `media/walk.py`): a page can still say nothing the game would have to
take on trust as words.

### The model's own pause, held ready

**Why.** A moment waits because its words say so: "From 0 to 180 seconds, she stays in
place, waiting." Nobody has seen whether that holds. The model's maker asks, in its own
guide, for a story in which no silence lasts two seconds, so it may not. The model has a
pause, and the maker asked for it to be ready: `paracosm set scenes.hold pause`. As the
game ships a moment is held by its words (`scenes.hold = "words"`), and the page is told
nothing of pausing.

**What the vendor's code does**, read from the kit as installed:

| | |
| --- | --- |
| Pausing | Answers only once the scene has really stopped. It may be asked only of a scene that is running |
| While paused | The connection that carries the picture is dropped. No picture is sent, and no sound |
| A sentence | Is sent to the model at once, by a scene that is running or paused. Whether the model took it is in its answer, and the kit for the web does not pass that on |
| Going on | Makes the connection again, and answers once the picture plays. It may be asked only of a scene that is paused |

**What the model's maker does in its own kits for phones** (its pages for them, read in
full on 29 December; the web kit's page says none of this):

| | |
| --- | --- |
| A sentence given during a pause | Is kept by the kit, the last one only, and sent when the scene is running again. The call answers "not accepted" until then |
| Going on soon after a pause | The kit waits until three seconds have passed since the pause held: the maker's servers are still putting the paused scene away |
| Going on that fails | Is tried three times, a second, two and three apart |
| Pausing again | Not within three seconds of going on |

**What the page does**, for a scene the game says to hold by the pause:

1. The opening shot is left on the screen a second and a half.
2. The pause is asked for. While it is on its way the page keeps the picture, a frame at
   a time, on a canvas of the picture's own size. When the scene stops sending a picture,
   the last frame kept is shown in its place.
3. At the tap the game is told first, as always. A pause still on its way is let finish:
   a scene that is stopping cannot be told to go on. A pause that held less than three
   seconds ago is given the rest of them.
4. The scene is told to go on. When the picture plays again the kept frame is taken away.
5. Then, running, the scene is told the act's sentence.

**The order was the other way round as first built** (28 December: the sentence, then
going on), because the web kit takes a sentence from a paused scene. It was changed the
next day, on reading what the maker's own phone kits do. A sentence sent during a pause
may not be taken, and the web kit would not have said so: the act would simply not have
happened. Told once the scene runs, a sentence stands exactly as it does in a scene held
by its words, which is the case every part of this was built for first. The going on is
tried once, not three times: a scene has a minute in all, and a try that times out has
used a quarter of it.

A tap that comes before the pause is asked for needs none. A model that will not pause
leaves the moment to its words. A scene that pauses and will not go on cannot show the
act: it is told nothing more, the page says so, and the choice stands, because the game
had it first.

**What it does not change.** Every second is billed: the vendor charges for the scene
being open, paused or not. The wait for a tap and the time an act is given are the
game's, as before. An act now starts about three seconds later than its tap, the time
it takes to go on, and up to three more for a tap that follows the pause at once: if it
is cut short, `act_seconds` is the setting.

**Sound.** Going on brings a new connection, and with it a new sound track, which a
browser is asked about afresh. So the sound's button counts a tap only for the track it
came after, and may read "Tap for sound" again once the act begins.

**What the maker reads afterwards:** "The moment was held by the model's own pause.", or
"The model would not pause: the moment was held by its words alone.", or "The model
paused and would not go on, so the act was not shown."

### A place the vendor built, opened again

**Why.** Half of what a try costs is building: the vendor's clock runs for the 30 to 45
seconds its model takes to build the place from the picture and the words, $1.05 to $1.60.
A start that came to nothing built it again from nothing each time. The vendor keeps
every place it builds, and opens one again by its name.

**Whose name it is.** The model tells the name to the scene's page and to nobody else:
there is no list to ask for. So the page hands it on, with each word that it is still
there and as it leaves (`place`). The game takes only what a name can look like, and
keeps it under what the place was built from: the model, the words, the settings and the
picture (`place_key` in `media/walk.py`). Change any of them and it is another place.

**A start** looks under that for a kept name. With one, the scene is started by opening
the place (`attach_world`), with no picture handed over and nothing to build. Without
one it builds, as before.

| What happened | The kept name |
| --- | --- |
| A start built its place and did not play | Kept: that place was built and paid for, and the next start opens it |
| A start opened a kept place and did not play | Forgotten: the next start builds afresh, whatever the reason was |
| The vendor no longer has it | The page finds no place, builds it itself as it always could, and hands on the new name |
| A player's scene has no start left, or has played | Forgotten: there is no later start to open it for |
| The maker's test scene played | Kept: the next `paracosm walks try act` opens it |

So the most a kept place can cost is one start that did not play. `paracosm set
scenes.keep_places false` has every start build afresh.

**What the maker reads afterwards:** "It opened the place the vendor had kept from an
earlier try, with no building.", or "The place the vendor had kept from an earlier try
could not be opened, and its page built it again."

**Not known.** Whether a place opened again plays the same opening shot: it is the same
place, and each time it is played is a new telling.

### A clip of the act, kept

**Why here.** The vendor keeps no recording of a directed scene: its picture goes from
the model's maker straight to the player's browser. So the only place a clip of the act
can be made is that browser. (Bought from the model's maker directly, every scene is
recorded there, and this would not be needed.)

**What happens**, for a scene whose page is told to keep a clip (`tap.clip`):

1. When the act begins to be shown (after the sentence, and after the scene has gone on,
   where it was paused), the page starts the browser's own recorder on the picture it
   holds and the sound tracks that came for it (`app/src/lib/record.ts`).
2. As the scene ends the recorder is stopped, before the picture is let go of, and the
   game is told the scene is over, as always.
3. Then the page hands the file to the game (`POST /v1/walk/clip`), by its own token.
4. The game makes an ordinary video file of it and sends it to the chat of whoever
   played, with one line: "Your last act, as it played." A player's story is going on to
   its ending in the same chat, so the clip takes its turn behind that.
5. Nothing of it is kept by the game. What became of it is a word on the scene's row.

**The kind of file.** A phone's chat app plays H.264. The recorder is asked for that,
with AAC sound where the browser can record it and the sound it can record where it
cannot, and for the picture alone where the browser cannot put the sound in such a file.
A browser that can record none of these records nothing. A browser records in pieces, as
the vendor does, so the game's own rewriting (`media/mp4.py`) makes the ordinary file.

**What is handed over is anybody's bytes.** It is read as a recording or turned away
(`media/act_clip.py`): at most 16 megabytes, between one second and ninety, with a
picture a chat plays and nothing else in it. One file for one scene, only for a scene
that is over and in which an act was tapped, within ten minutes of the tap. It goes to
the chat of the player whose scene it was and to nobody else.

| Who | Is asked to record | Is sent the clip |
| --- | --- | --- |
| A player in a Telegram chat of their own | Yes | In that chat |
| A player in the app | No | The app has nowhere to be sent it yet |
| The maker's own test scene | Yes | In the maker's chat with the bot, where there is one |

`paracosm set scenes.keep_clips false` has nothing recorded.

**What the page says**, once the scene is over: "A clip of it is on its way to your
chat. Keep this page open a moment.", then "A clip of it is in your chat." A clip that
was not sent is not spoken of.

**What the maker reads afterwards:** "A clip of the act was sent to its player's chat (19
seconds, 1280 by 720, with sound).", or "A clip of the act was recorded (...), and was not
sent to a chat.", or "Its page handed over a recording that was not a clip the game could
send."

**Checked for real, as far as a machine here can.** Chromium's own recorder was run on
a drawn picture with a tone: its H.264 recordings, with sound and without, are rewritten
by the game into files that load and play in the browser with the same length, size and
sound. Two of them are the tests' fixtures. In the browser play-through the page records
its stand-in scene for real and the game reads the file. One thing learnt there: a
browser puts a sound track in a recording only while that sound is being played, which
is how the vendor's kit plays it.

**Not known.** Whether a phone records a scene well while it plays it. What Safari's
recorder hands over (a file in one piece is taken as it is, and one in pieces is
rewritten as any other). Whether a clip with the other kind of sound plays with its sound
in Telegram on an iPhone.

### The words a player reads, approved (29 December 2026)

Every new line to a player is a draft until the maker has read it. On 29 December the
maker was put each of these, one at a time, and approved all of them as written.

| Where a player reads it | The words |
| --- | --- |
| In the story's chat, while the moment is prepared | "The moment is being set for you to step into: about a minute. I will say here when it is ready. The choices above stay as they are: answer here if you would rather." |
| In the chat, when it is ready | "🌄 The moment is set. Step inside and do it yourself: it opens once, in your browser, and the act you tap there is your answer. Or answer here, as ever." |
| In the chat, only if a scene is ever sold singly | "Step into this moment and do it yourself: the act you tap there is your answer. 250 Stars, once." (the price is the price list's) |
| When there is no scene to open | "There is no moment to step into just now. A story has one: its last decision." |
| When the decision was answered in the chat first | "This moment has been answered in the game. The story has gone on from it." |
| When the story has moved on | "That moment is no longer set: the story has moved since. Where it still waits on its decision, step inside from under it." |
| When it belongs to a story put aside | "This moment belongs to a story you have put aside. Open that story again, and step inside from there." |
| When the last move is still waiting to be told | "Your last move in the game is still waiting to be told. Tap Try again there first, then step inside." |
| When the moment could not be prepared | "The moment could not be set this time. Nothing was taken for it. The choices above are as they were: answer here." |
| When the scene did not start | "The scene did not start. Nothing was taken for it: open it again from here, or answer above." |
| When the player comes back having tapped nothing | "You are back, and nothing was chosen. The moment is still yours: answer above." |
| On the sound's button | "Tap for sound", "Sound on", "Sound off" |
| Under the clip of the act, in the player's chat | "Your last act, as it played." |
| On the scene's page, while the clip is sent | "A clip of it is on its way to your chat. Keep this page open a moment." |
| On the scene's page, once it is sent | "A clip of it is in your chat." |

The entry about the clip in the draft privacy notice was approved to stand in that draft.
The notice as a whole is still a draft, and is read with the other legal words before the
game opens to the public.

Found while the lines were being put to the maker, and fixed the same day: while a clip
was on its way the page said "You can close this page." in the line above "Keep this page
open a moment." It now says that it can be closed only once the clip has been sent, or
could not be.

Not yet put to the maker: the rest of what the scene's own page says (what was chosen,
that a moment went by, that a scene could not show an act). They are on the screen in the
maker's own try, which is the place to judge them.

## Two kinds of scene

The model that runs a scene decides what kind it is, and the game works out which from the
model's name (`WalkConfig.kind` in `media/config.py`). One line of `config/media.toml`
changes the model, and everything below follows it.

| | A world (what ships) | A picture kept moving by its words |
| --- | --- | --- |
| Model | HappyOyster Adventure, Alibaba Cloud's, which Reactor resells (`reactor/happy-oyster-adventure`). The maker played every model on offer and chose this one | LingBot World 2 (`reactor/lingbot-world-2`), which the first build ran on |
| How it is made | Once, from one picture and one paragraph, in about half a minute. Nothing is rewritten afterwards | The picture is animated at once, and the page sends its description again each time the player starts or stops walking |
| What is written for it | Five parts in the model maker's own order: who is played, how they stand, what is around them, what moves by itself, the light; and the one thing to do there, with what it does when it is done (below). Code adds the story's art style and the view (`World` in `media/walk_scene.py`, `prompts/walk-world.md`) | A place, how the frame holds its figure, how they stand, how they walk, and a clause for each thing to do (`Scene`, `prompts/walk.md`) |
| How it is steered | A direction to walk in, a direction to look in, and an action, each held for as long as the player holds it. The world says which actions it has | Walking and looking, and up to four things to do that the story gave it |
| Where the picture comes from | Alibaba Cloud's video network, straight to the browser. Reactor starts and bills the scene and never carries the picture | Reactor |
| When it counts as playing | When its page holds a picture of real size. The vendor keeps no recording of a world, so there is nothing else to go by | When the vendor's own recording shows it playing |
| How long | 60 seconds, after the half minute it takes to build | 90 seconds |
| What it costs the game | About $3 (see Money) | About 80 cents |

The rest of a scene's life is the same for both, and so is everything a player is
promised.

## What the player sees

1. On the card a story ends on, and on its card in `/saves`, a **Step inside** button.
   It is there for a player whose plan includes scenes (Architect: two every 30 days),
   who holds one bought on its own, or to whom one can be sold. Private stories only.
   In a pilot none of those is true of anyone: the top plan is not sold, and payments are
   off. So the pilot's plan can carry scenes of its own, as many a month as the maker says
   (`paracosm walks pilot 2`), for everyone let in while the doors are closed.
2. "The last place of *the story* is being built for you to step into: about a minute."
3. "Your scene is ready", with a button. Tapping it answers with a link that is good for
   two minutes and one opening.
4. The link opens a page in the browser: a line to wait in if every place is taken, then
   "Building your world" for about half a minute, then the moving picture. One thumb
   walks and the other looks, on two sticks. A line says the one thing there is to do
   ("Walk up to the bell tower and ring the bell."), from before the place opens until
   the minute is up. Jump and Sprint are always there, and the world adds a button for
   each action it has of its own (a door, a horse); the one for setting a hand to
   something reads what the thing is ("Ring the bell"). A clock
   counts the minute down, and there is a way to leave. On a keyboard, W A S D walk, the
   arrows look, Space jumps and Shift sprints.

   A link tapped in a chat opens in the chat app's own browser. There the page stops
   before anything is started: "Open this in Safari", with a button that hands the link
   to the phone's browser, one that copies it, and "Play it here" for whoever would
   rather try.
5. Back in the game: "You are back. The story is as you left it."

## One thing to do (24 December 2026)

The owner stepped into a scene at the end of their first story: "I could look and move
around, but nothing happened and there was no reason to stay." A world was written as a
place and nothing else. The first kind of scene had up to four things to do that its
story gave it, and they were lost when the game moved to a world: a world is built once,
and nothing can be said to it afterwards.

So the one thing is written into the world before it is built.

- **The writer is asked for it** (`prompts/walk-world.md`): the thing the story was about,
  or what its ending left standing, that answers a hand laid on it. A bell to ring, a
  gate to open, a lamp to light. It is put at the far end of the way, so that reaching it
  is a walk. Never a person or an animal, and nothing that is hurt: nobody is fought in a
  scene.
- **The model is told what it does** (`World.aim`, in the paragraph, straight after the
  place): "when she strikes it, it swings wide and rings, and snow slides from the
  tower's eaves". The model's maker says it does only what is written, reaction included.
- **The player is told what it is** (`World.to_do`): one line on the scene's page, from
  before the place opens until the minute is up.
- **The button says so** (`World.deed`). The model has one action for setting a hand to
  something, and calls it "attack". Where the world offers it, its button reads what the
  thing is. The line and the button's words never reach the model.
- A thing to do that will not do (it speaks of the machinery, or is not one to show) does
  not spoil the place: the world stands without it, as worlds did. So does a world kept
  before there was one.
- The maker's own test place has one: `paracosm walks try` opens a lane with a bell tower
  at its end, and asks you to ring the bell.

**Not known.** Whether the model does it. Everything up to the picture is checked here
(the writer's parts, what is sent, the page in a real browser against a stand-in world).
A world keeps no recording and its picture goes straight from its maker to a phone, so
this build has never seen one. What a real hero does at a real bell is seen for the first
time on the owner's phone, and if nothing answers, that is the next thing to find out.

### The button that did nothing (24 December 2026)

The owner stepped into the scene at the end of a story of their own: "The action button
didn't work." Nothing of it could be seen from here, and nothing had been written down:
a scene's line said that it played, for how long and at what cost.

**What was wrong, as far as it can be read.** The model's maker lists a world's actions in
lower case: `dash`, `jump`, `crouch`, `attack`, and for the place `open_close_door` and
its like. The kit that sends them knows four by another spelling, each with a key of its
own (`Jump` is Space, `Attack` is J, `Crouch` is K, `Sprint` is L), and passes any other
word to the model untouched. The page sent a world's action exactly as the world listed
it. So the button for the thing to do sent `attack`, which the kit did not turn into its
key and the model does nothing with. Jump and Sprint, which the page sends in the kit's
spelling, were never affected. The button was built against a stand-in world that listed
actions in a spelling of this build's own; no real world had been seen.

**What changed.**

- A world's word for one of the four is sent in the kit's spelling (`sentAs`, in
  `app/src/lib/walk.ts`): `attack` goes as `Attack`, `crouch` as `Crouch`, and `dash` as
  `Sprint`, which has its own button already. Any other word is the world's own and goes
  as the world spells it.
- The thing to do always has its button, first in the row, whether or not the world
  listed the action: the page has told the player there is a thing to do.
- A press the model refuses is no longer dropped. The page counts what the world listed
  (in the world's spelling), each press as it was sent, and each refusal under the
  vendor's own code, and tells the game with the rest of what it says of itself. The
  count has one fixed form, checked where it is written down (`DID_RE`).
- `paracosm walks` reads it out for a scene that played: "Its world listed dash, jump,
  crouch, attack; pressed: Attack 3 times, Jump once; the model refused 3 times
  (10010001)." A story's pack carries it too, in `walk.json`.
- The code that speaks to the kit is run by a test for the first time
  (`app/tests/oyster.test.ts`), against a stand-in for the kit.

**Still not known.** Whether the model, sent the right key, does what the world was told
the thing does. That is one more real try, and its line will say what was listed and
pressed. If the key is taken and nothing answers, the fault is in how the world is
written, and the next step is there.

**Worth knowing.** The model's maker now documents a newer version (1.5) that takes a
sentence while a world runs ("make the sky look like dusk") and lets a scene run up to
ten minutes. A thing to do could then be told to the world at the moment its button is
pressed, which is what a scene has lacked from the start. Whether the vendor in use
serves that version is not known; nothing is built on it.

## The rules, and where each is held

| Rule | How | Tested by |
| --- | --- | --- |
| A scene is built from what its player saw, never from the story's hidden plan | The writer is handed the title, the place, the last scene, the hero's look, the art style and the journal (`media/walk_scene.py`) | A marker planted in the hidden plan appears in nothing sent to a model or to the vendor |
| Every word bound for the vendor passes the hard lines and the rating, and holds no name | Each part is checked as a picture's prompt is; names are replaced by looks | `tests/test_walk_scene.py` |
| A link opens once, and only its buyer can make one | A pass is made by a tap from the signed-in buyer, kept only as a hash, and traded for the page's own token in one statement | A used, stale, replaced, made-up or raced pass is refused |
| The vendor's key never leaves the engine | The page is handed a token that reaches that one scene | The key is in nothing the page is sent (unit tests and the browser test) |
| Nothing is taken until the scene is playing | A credit, or one of the plan's scenes, is spent when the vendor's own recording shows the scene playing. The vendor keeps no recording of a world, so there the page's word is what there is: that it holds a picture of real size. A world is marked as playing, and paid for, on that word and not when the watcher next comes round, so that a player who looks and leaves at once has still stepped inside | A scene that never begins costs its player nothing; a page that lies about when it began gains nothing where there is a recording to go by; `test_a_world_left_the_moment_its_picture_arrived_was_still_stepped_into` |
| Nothing is started where a scene may not play | Before its pass is traded, the page looks at where it was opened. In a browser inside another app, or in one that cannot receive live video, it stops and offers the way to the phone's own browser. Nothing is asked of the game until the player goes on, so the pass is still good and no scene is running. If they play it where they are, the game is told where that was, and the scene's line to the maker says so | `app/tests/door.test.tsx`; the browser test, as a visitor inside Telegram's browser; `test_a_scene_says_where_its_page_was_opened` |
| A scene someone is watching is not ended because its record is late | The recording runs behind the picture. A scene not yet recorded is ended forty seconds after it was started, unless its page is showing a picture: then the recording has thirty seconds from that first picture to show it too (`record_seconds`). Nothing is taken in that time, and how far the record ran behind is logged with each scene that starts | `test_a_scene_its_page_is_showing_is_given_time_for_the_vendors_recording`; a page that only says it shows one is ended when that time is up |
| A scene that does not play says how far it got | Its page tells the game which step it has reached (joining, joined, the model has its picture and words or its world is being built and then is built, the model has begun, a picture is on the page) and the vendor's own short code for whatever is in the way. Only a step from that list and a code of that shape are written down: never an error's own sentence. When the game ends a scene it also notes how the vendor had it | `test_a_page_says_how_far_it_got_and_that_is_all_it_may_say`, and the browser test |
| A scene that plays says what its buttons did | Its page counts what the world listed (in the world's own spelling), each press as it was sent, and each press the model refused under the vendor's own code, and says so with the rest of what it says of itself. The count has one fixed form (`DID_RE`); anything else a page sends is dropped. `paracosm walks` reads it out, and a story's pack carries it | A count in the form is kept, and one in any other is not; the line for a scene that played reads it out; the page sends it as it leaves; the browser test reads it back through the maker's own command |
| A scene stops at its time however the page behaves | The engine ends it when its time is up (sixty seconds for a world), when its page goes quiet, or when its player leaves. A watcher with a thread of its own does this, and picks scenes up again after a restart. Behind that, the vendor ends it by itself at a length set when it was made | An engine restarted mid-scene; an engine that stays down |
| A page that asks twice starts one scene | Asks to begin are taken one at a time, and each is read again when its turn comes: a second tap or a reload finds the scene its first ask began. No new pass is made for a scene that has begun | Two asks from one page in the same moment; a pass asked for after the scene began |
| Marked as playing and paid for in one step, and closed by what is true of it | The watcher and a leaving page can each read a scene a moment before the other writes. Each write is made only if the scene is still the run its writer read, and a scene is read again, booked and closed in one transaction | A look that finds the recording after the page has left; a scene closed from a copy read before it played |
| Nothing runs at the vendor that the game does not hold | A run is written down in the same step as its scene is given it. Every twenty seconds the watcher looks for a run that no scene names: it is ended, and booked to the game and to no player. A cutscene's run has no scene, so it is taken for one only after half an hour | A scene taken from its page while it was being started; a run with no scene; a vendor that cannot be reached |
| A short line | Scenes beyond the places free wait in the order they asked, and are told how many are ahead. A busy vendor is a wait, not a failure | `test_scenes_beyond_the_places_free_wait_in_order` |
| The books | Each scene is booked at the seconds the vendor reports times the vendor's listed price | The ledger against the stand-in vendor's own count |
| The vendor's count is set beside the game's, once for each day | Sessions and seconds for the day, model by model. If the vendor counted clearly more, scenes are closed and the maker is told the day and both counts. A day is checked once, however often the game starts; a day that began before this machine held the vendor's key is never judged; and a difference the maker has answered (`paracosm walks on`) does not close scenes again. An account that anything besides the game uses will trip it on each day it is so used | `test_a_machine_new_to_scenes_is_not_judged_on_what_its_account_did_before`, `test_a_day_is_checked_once_so_a_difference_answered_does_not_close_scenes_again`, and for real on the maker's own machine, where the first version of it closed scenes at every restart |
| A page that cannot show a kind of scene starts none | The page says which kinds it can show when it asks for a scene to begin. One from before a kind existed is told, in words, to open the scene again, before anything is started at the vendor | `test_a_page_that_cannot_show_a_world_is_turned_away_before_anything_is_started` |
| The game offers nobody a kind of scene its own pages cannot show | The web build says which kinds it shows in a small file (`site/can.json`, written from the page's own list when it is built). An engine brought up to date ahead of its pages offers and starts nothing, and `paracosm walks` says why | `test_an_engine_ahead_of_its_pages_offers_and_starts_no_scene` |
| Only the game's own scenes can close scenes | In the daily check each of the vendor's sessions is one the game booked, one the game's own key started and the game did not book, or other use of the account. Only the second closes scenes. Other use is counted and shown, and closes nothing | `test_other_use_of_the_vendors_account_is_counted_apart_and_closes_nothing`, `test_a_scene_the_games_own_key_started_and_the_game_never_booked_closes_scenes` |
| A model the vendor retires is noticed, said once, and its scene is no longer offered | On 27 December the vendor retired the model the walked scene ran on, after five days' notice in its list of models, in a header on every scene it started, and on its own pages. The game read none of them, and went on offering a scene that could not open. Each is now read: the list a few times a day, the header on every start, and a `410` on a start. A scene whose model is gone is offered to nobody; scenes as a whole stay open, because each kind runs on a model of its own (`media/retired.py`) | `test_retired.py` |
| An account with no credit closes scenes, and the maker is told | The owner's first scene was ended early by the vendor, with its own reason for it: the game's account there had run dry. After that the vendor refused every start, the game went on offering scenes that "could not be started just now", and a longer clip was tried and refused at every ending. Nobody was told. Now the first sign of it (a start refused for want of funds, a scene the vendor ends for it, a longer clip refused for it) closes scenes and is written down once (`media/funds.py`). The running game tells the maker within five minutes, with the one thing to do. A scene cut short this way is given back to its player. No longer clip is tried while the account is dry. `paracosm walks on` is the maker saying there is credit again. A start that is refused is not known to be for want of credit: the vendor answers "payment required" for a key that has reached its own spending limit and for billing never set up as well, and does not say which (its pages, read in full on 29 December). So a refusal is told with all three and what puts each right; a scene the vendor ends while it plays names its own reason, and is told as that | `test_an_account_with_no_credit_closes_scenes_and_the_maker_is_told_once`, `test_a_scene_cut_short_because_the_account_ran_dry_is_given_back_and_the_maker_told` |
| It ships off | The `walks` switch; the single scene and Architect are not on sale | `test_with_the_switch_off_nothing_is_offered_opened_or_started` |

The drill runs the same rules under load: `paracosm drill --scenes 120 --faults`, and
`--break pass`, which has the engine honour a used pass and must fail.

## A scene's life

```
asked ──► building ──► ready ──► entered ──► live ──► done
              │           │         │          │
              ▼           ▼         ▼          ▼
            failed     expired    ready      failed
         (not built)  (a week,  (it never   (the vendor's own
                      unopened)  began: up   checker stopped it:
                                 to three    given back)
                                 times)
```

- **building.** A job. The top writer makes the scene's parts; code checks them, and the
  picture service draws one wide still from the same parts, so the words and the picture
  cannot disagree. A world's still is drawn as the world will be seen: from close behind
  the hero, with the way ahead open. A still a world cannot open on (over two megabytes,
  or not between 3:2 and 2:1) fails the build before anything is started. Both are kept
  beside the story, so a second scene of the same story is the same place and is not
  written twice; a scene kept for the other kind of model is made again.
- **ready.** Said at the table. The tap makes a pass.
- **entered.** The page traded the pass and asked to begin, a place was free, and the
  engine started the scene at the vendor: the still handed over, a token minted for that
  one session with a longest length, and, for a world, the word to build itself sent with
  the start, so that it is building before the page has found its way in. The vendor's
  meter is running from here.
- **live.** It is playing: the vendor's recording shows it, or, for a world, its page
  holds a picture. Now it is paid for, and its time is counted from here.
- **done.** Ended at its time, or by its player, or because its page went away. Booked.

Whether the vendor acts on the word to build that is sent with the start **is not known**:
its documentation describes the mechanism for every model, and it was seen to work on the
first model only. So the page checks. If the model knows of no world when the page joins,
the page asks the game for the still and builds the world itself, the way the vendor's own
example app does, and says so. `paracosm walks` then adds to that scene's line: "Its page
had to build the world itself". The scene plays either way; the second way starts its
build a few seconds later.

## Three secrets, and what each can do

| Secret | Who holds it | What it can do | How long |
| --- | --- | --- | --- |
| The pass | Whoever was handed the link | Be traded, once, for a page's token | Two minutes |
| The page's token | That one browser tab | Ask for its scene to begin, say it is still there, say it has left | Until the scene is over |
| The vendor's token | The same tab | Join that one session at the vendor | A little longer than the scene |

None of them is the vendor's key, and none is a player's session. The pass is taken out
of the page's address as soon as it is read.

## The page

`app/src/app/walk.tsx`, in the web build only. It trades the pass, and hands a world to a
screen of its own (`src/components/walk-world.tsx`, with its sticks and held buttons in
`walk-pads.web.tsx`). The vendors' browser code is in two files, one for each kind
(`src/lib/oyster.web.ts`, `src/lib/projector.web.ts`), and in files of its own in the
build, which no other page asks for; `scripts/site.sh` and `scripts/ios-check.mjs` fail if
that stops being so. The heaviest of those files, a megabyte of live-video code from
Alibaba Cloud, is fetched only when a real world is opened. An iPhone build carries none
of it: there a scene opens in the browser.

**A world's page.** It follows the vendor's own example app step by step: join the scene,
wait for its world to be built, open its picture, then hold what the player holds. A
direction to walk in and one to look in are sent when they change, and the kit repeats
them every third of a second by itself, because the model takes one command for each
piece of picture it makes. A stick means one of eight directions, and nothing while the
thumb is within fourteen pixels of where it came down. Each stick keeps the thumb that
came down on it, so one thumb walks while the other looks. The world's own actions are
offered only when the world names them, in its own words, and anything it sends that is
not a plain word for an action is not shown. A key still down when the page is looked
away from would steer for ever, so looking away lets everything go.

With the phone on its side the picture is nearly twice as large, and the page says so
while it is held upright.

**Before the pass is traded** (`src/lib/door.ts`). On the maker's phone the first scenes
loaded in Safari and not in the browser inside Telegram, and on this model a scene that
is started and shows no picture costs the game as much as one that plays. So the page
looks first. What it goes by was read from Telegram's own published source on 15 December
2026, and has not been seen on a phone:

- Telegram's browser, on iPhone and on Android, calls itself what Safari or Chrome does,
  so its name tells nothing. It does give every page an object of its own
  (`TelegramWebviewProxy`), and that is what the page looks for. Other apps' browsers are
  told by the usual signs: on an iPhone, no "Safari" in the name; on Android, the mark of
  a web view; or the app's own name.
- On iPhone, Telegram's browser hands any address that is not a web address to the phone,
  and Safari answers to `x-safari-https://` from iOS 17. On Android it does the same, and
  Chrome answers to `googlechrome://navigate?url=`. That is the "Open in Safari" or
  "Open in Chrome" button. Only the game's own link, over https, is ever handed on.
- If the phone does not take it, two ways out need nothing of the app: the link can be
  copied, and every such browser has "Open in Safari" or "Open in Chrome" in its own
  menu. The pass stays in the page's address while the page asks, so that menu carries
  it.

Whether the new model plays inside Telegram's browser is not known. A player may try
("Play it here"), and each scene's line in `paracosm walks` then ends "It was opened in
the browser inside Telegram", whether it played or not. A few of those lines will say
whether the question should go on being asked.

**A picture kept moving by its words.** The page sends the description again as the player
starts and stops walking, and adds a sentence while something is being done, as the
vendor's guide says to.

**In the game's own tests** there is no vendor: the game says so to the page when it tells
it to go (`standin`, set only by a game run on the stand-in vendor), and the page draws a
picture of its own that answers what is held. The browser test plays a world that way,
with two thumbs at once, and then opens a second scene with the vendors' real code doing
the work and nothing off the game's own address let through, to see that a scene which
cannot be joined says so.

It counts the picture as moving only when the video has the size of a picture. When a
connection fails a browser shows a black frame two pixels square and calls it playing.

It tells the scene to begin only when the model says it has taken in its picture and its
words, as the vendor's own example does: a model told to begin before then refuses. If
the model says nothing of itself the page asks anyway after three seconds, and it asks
again every few seconds for as long as the scene has not begun. Asking a scene that has
begun changes nothing.

When a scene does not start, the page says so and, under it, how far it had got, with
the vendor's code: "It stopped while this page was joining the scene. Code:
UNAUTHORIZED." That line is for whoever looks into it. The same step reaches the game,
and `paracosm walks` shows it.

## Money

| What | Figure | Where |
| --- | --- | --- |
| A whole scene | about **$3.02**: the vendor bills 2.78 cents for every second a scene is held, the building included, so about 105 seconds for a minute of play ($2.92), and ten cents for the writing and the still. **An estimate until a real scene is measured**: nothing of this model has been run for real yet | `config/econ.toml`, `media.toml` |
| A start that comes to nothing | from a few cents (the page leaves at once) to about **$4.30** (the picture never arrives and the scene is held for its whole two and a half minutes). Where a network will not carry the picture, about $3. Paid by the game, never by the player | `media.toml`: `attach_seconds` |
| Starts that come to nothing, per player | three a day, then none until tomorrow; the scene is kept | `media.toml`: `misses_a_day` |
| Scenes in a day, in all | $30, then they rest until tomorrow: about eight, the maker's own tests among them. A scene is let in only if its longest possible run still fits | `media.toml`: `daily_usd` |
| Scenes at once | four, and never more than the account's own limit less one | `media.toml`: `places` |
| The first kind of model, for comparison | about $0.80 a scene, and 14 to 28 cents for a start that comes to nothing | |

A scene on this model costs nearly four times what the first one did, and a failed start
can cost as much as a scene. The single scene at $4.99 still covers it ($3.25 reaches the
game on Telegram, $4.24 on iPhone). Architect's two scenes a month no longer do, on this
route: see `docs/design/PRICING.md`. Bought from Alibaba Cloud directly, the same scene
would be about $1.80; the maker chose the reseller for now.

## The maker's commands

| To | Run |
| --- | --- |
| Give the game the vendor's key and open scenes | `paracosm walks on` |
| Open one yourself, on your phone, with no story behind it | `paracosm walks try` |
| The same place as a photograph and not a painting, to see how the model takes each | `paracosm walks try photo` |
| The directed scene: a moment that waits, and two acts to tap | `paracosm walks try act` |
| See how they stand, what became of the last few, and the vendor's own count | `paracosm walks` |
| Close them | `paracosm walks off` |
| Offer everyone you have let in so many a month, while the doors are closed | `paracosm walks pilot 2` (0 for none) |
| Put the single scene on sale | `paracosm set sell.walk true` |

`paracosm walks` and `paracosm doctor` say who is offered a scene when a story ends, or
what still stands in the way of anyone being offered one. Open is not the same as
offered: a scene also needs a still to open on, so the picture service's key
(`paracosm media on`), and a player with scenes on their plan or one that can be sold.

The page needs the game's site to have an address of its own first
(`paracosm site play.example.com`).

**`paracosm walks try` runs the game's own half first.** A scene has two halves: the
game's (the still handed to the vendor, a token made, a scene started with that token and
told to begin) and the browser's (joining it and showing its picture). Before it makes a
link, the command runs the first half by itself with nobody watching and says each step
that worked. A world is started, told to build, held for three seconds to see that the
vendor does not refuse its picture or its words, and ended: about ten cents. A picture
kept moving by its words is run for three steps of the model and its recording read
back: about two cents. Either is booked and written down as a run of the game's own, so
the day's count beside the vendor's stays true. If a step fails it says which and what the
vendor answered, and makes no link. So when a scene does not play, the fault is known to
be on one side or the other. Then it sends the link to the maker's own chat with the bot
as a button, and prints it as well.

Only what a scene cannot start without counts as failing there. A run that is slow to
finish, or a recording that is slow to appear, is said on a line marked `?` and stops
nothing: how long the vendor takes over those was never measured. The rehearsal's run is
written down as its own kind, so that the game's sweep for runs nothing holds leaves it
alone while it is in progress. If the command is stopped it ends its run and books it; if
it is killed outright, the sweep does both three minutes later. Either way it is booked
once.

**What became of the last scenes** is in `paracosm walks` and in `paracosm report`, a line
each: when, whether it played, how far its page got if it did not, and what it cost. No
name, id or anyone's words is in a line.

The stand-in vendor's own key reaches a stand-in and never the vendor: the app's browser
test runs these commands, and must not start a scene anywhere real.

## Cutscenes: where a chapter closes, and the longer kind

- **Where a chapter closes.** Architect's ten cutscenes a month come at a chapter's end
  as well as at the story's (`tiers.toml`: `chapter_cutscenes`). A clip takes the best
  part of a minute; whoever plays on is shown it in the chapter that follows, with a
  line saying what it is.
- **The longer kind.** A cutscene is five seconds made from a still, for twenty cents.
  `paracosm switch steered_clips on` has the game try first to make it at the video
  vendor instead: about twenty seconds, told a start and then three or four things that
  happen, as the model's maker says to tell it ([`MEDIA.md`](MEDIA.md), "The longer clip
  is told a start"), for about five cents. The vendor runs it with nobody watching, and its recording
  is fetched and made into one ordinary file (`media/steered.py`, `media/mp4.py`). Any
  trouble at all, and the short kind is made. Only in a chat for now: the app is shown a
  clip by its address, and this one has none that lasts.

  Three things hold it in. It is tried once for a clip: a job picked up again after the
  game stopped in the middle goes straight to the short kind, and what the vendor ran
  the first time is booked by the watcher of its runs. A job that is slow says that it
  is alive as it waits, so the queue does not take it for dead after five minutes and
  start it again beside itself (`Jobs.touch`). And it is held to the day's limit on
  everything made, as any other piece is.

## Not built

- A scene at a group's table.
- The scene shown inside the iPhone app. It opens in the browser. Whether App Review
  minds that for a scene bought in the app is not known; the single scene is not on
  sale there.
- The longer cutscene in the app.
- The vendor's showpiece model, at many times the price.
- Buying the models from Alibaba Cloud directly. It would give a last act scripted beat
  by beat, with voices and a narrator, the story's own faces held, and a recording of
  every scene. It needs an Alibaba Cloud account, which the maker could not open on 15
  December and will try again (Review 14), and its own half of the engine.
- A walk on the vendor's new world model (version 1.5), in place of the one it retired on
  27 December. The maker chose the last act and no walk (Review 14).
- A speaking character. After launch (Review 14).
- A kept clip for a player in the app: the app has nowhere to be sent one yet.
- Having Telegram itself open a scene's link in the phone's browser. A bot cannot say
  how a link in a chat is opened; a Mini App can, and a scene's link is not one.
- Limiting where the vendors' code on the scene's page may send anything. It runs on the
  game's own address, as all of a page's code does.
