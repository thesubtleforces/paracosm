# Which model should run a step-inside scene, and how to drive it

*15 December 2026. Read from the video vendor's public cookbook
(`reactor-team/reactor-cookbook`, at `6d98f8c`), its reference apps
(`reactor-team/create-reactor-app`, at `9f989d6`), its documentation and its API's own
model list. Tested with 26 short runs with nobody watching, for $8.08 of the seed
budget's media line. Nothing here was seen on a phone.*

## Why this was done

The maker played the first real scene on 15 December and called it "a buggy mess and
completely unplayable". The vendor's own recording of that scene agreed: true for about
twenty seconds, then the bell melted, the sky filled with streaks, and by 54 seconds the
picture was somewhere else. The maker then pointed at the vendor's cookbook: "We could be
using lingbot way better. There's some other models that might also fit better."

## What was wrong with the first scene

Three things, heaviest first. All three were mine.

1. **The test scene was built against the model's own guide.** It cast a bell as the
   subject the picture follows and opened on a tall picture looking up into it. The model
   wants a person seen from behind in a wide picture, and when the words and the picture
   disagree "the image wins, with the loss showing up as artifacts rather than an error".
   Told to follow a bell that cannot walk, it invented one that could.
2. **The page let a direction be held without end.** The vendor's guide: "a long
   continuous hold accumulates drift (identity morphs, colors smear)", and "a released
   key cannot restore a world that has already drifted".
3. **Looking around went through the wrong control.** The page sent the look keys and
   never set a turning speed. The vendor's own apps turn the view through the camera-pose
   channel, and set the look keys' speed to about 2 degrees a step where the default is 5.

## What the vendor serves (its own list, 15 December)

Forty-nine models. The ones that make a place to be in:

| Model | A second | What it is | Starts from our picture | Walk | Seen from here |
| --- | --- | --- | --- | --- | --- |
| LingBot World 2 (in use) | 0.70 c | A world from one picture and a description; moved with keys and camera-pose | Yes | Yes | Yes: it keeps a recording |
| ABot World Halo | 0.50 c | A character walked through a game world, with sound; a first frame, up to five views of the character, a scene; actions by description; no length limit | Yes | Yes | **No**: it keeps no recording |
| Genie 4 | 10 c | Worlds from a description, a picture or both, with sound; a world lasts a minute or two | Yes | Yes | **No**: the one run showed nothing |
| EdenLive | 0.17 c | Repaints a draft video in a chosen look: one of seven built-in fighting games, or a simple 3D game the page itself runs | As the look only | In the draft game | No: it needs the page's own game |
| Orbis (stable) | 0.97 c | Long, steady video steered by descriptions, with sound, up to 1080p | Yes | No | Yes |
| LongLive 2 | 0.17 c | Long video with shot changes, from a description | No | No | Not run |
| HappyOyster Adventure | 2.78 c | A walkable world from a paragraph; the picture comes from its maker, not through the vendor | No | Yes | Not run |
| PixVerse R2 Director | 3.57 c | A world directed clip by clip, each five to ten seconds | From up to six pictures | No | Not run |

This session's network carries ordinary web requests only. It cannot receive live video,
so a model is seen here only through the recording the vendor keeps of it.

## What the runs showed

Every run held one set of controls from start to finish: the vendor's web requests take
controls only at the start. One frame every two seconds was read from each recording.

| Run | Result |
| --- | --- |
| The first test scene, as the maker played it | True for 20 seconds, then melted |
| A rebuilt scene (the hero from behind in a village square), gouache, at rest | True for about 25 seconds, then the flat pale sky went cyan; the ground and the hero stayed true for 65 seconds |
| The same, as a linocut, at rest | No change in the 20 seconds run |
| The same, like a photograph, at rest | No change in the 26 seconds run |
| The same, an action described (she strikes a tuning fork) | Plays, and stays clean; the fork came out as a red stick, because the picture did not show one |
| The same, walking forward, gouache | About 6 seconds, then the colours smear and the place melts |
| The same, walking forward, like a photograph | About 10 seconds |
| The same, look held, fast and slow | The view never turns, and the colours run away within seconds |
| **The vendor's own example** (an officer in a night alley), walking forward 30 seconds | Walks the whole time. Turns blue around 10 seconds, loses the end of the alley around 20, recovers by 27 |
| **Our village the vendor's way** (close behind the hero, a lane leading ahead, a description that says what may never change), painted and photograph-like, walking forward 30 seconds | Walks the whole time, the hero the same throughout. The snow picks up blue streaks from about 12 seconds |
| Orbis, our square | Steady for 131 seconds, but it repainted the picture in its own look within seconds and wandered by itself |
| ABot World Halo, our square, walking and an action | Ran and was billed. Nothing to look at |
| Genie 4, our lane | $2.02 for 20 seconds. The recording holds a flat dark frame |

Two things cost more than they should have. Orbis ignores the number of steps a run is
given and ran 131 seconds ($1.27) before it was stopped by hand. Genie 4 is billed from
the moment its session opens, whether or not a world appears.

## What this settles, and what it does not

**Settled.** The model in use can carry a walk when it is driven the vendor's way: thirty
seconds of nonstop walking with the hero intact, against six seconds before. Dark,
textured places hold best (the vendor's showcase is a wet alley at night). Large pale
areas, snow and sky, are where the picture gives first. Orbis, LongLive, HappyOyster and
PixVerse are not for this: none of them both starts from the story's own picture and
walks.

**Not settled.** ABot World Halo is the better fit on paper: it is made for a character
walked through a world, keeps the hero's look from reference pictures, has sound, takes
actions by description, and costs less. It cannot be judged without a browser that
receives live video. The same goes for Genie 4, which at $6 a minute could only ever be a
showpiece. EdenLive is the one design in which nothing can melt, because a real 3D scene
underneath does the walking; it needs a small 3D stage built for each kind of place.

## How the walk model is driven, from the vendor's own material

**The opening picture** (the vendor's three example frames, and its guide):

- 16:9. The subject from close behind and slightly above, its back filling the middle of
  the frame, about half the frame's height.
- An open route ahead to a vanishing point: an alley, a lane, open water. Not a closed
  square.
- Detail in every part of the frame. No large flat pale area. No paper border.
- Everything the description names is in the picture, and nothing else is named. A thing
  named and not shown is conjured, badly.
- Derived from the description, not written apart from it.

**The description.** One paragraph or more: "Short prompts produce choppy, unstable
output." Two shapes are in the vendor's own apps. The reference app's layers: a base (who
and where, with the two to four things that define the place pinned as "EXACTLY ONE ... at
a fixed position"), a camera sentence and a movement sentence each in a still and a moving
form, and a clause for each thing that can be made to happen. The arcade's contract: an
"IMMUTABLE SUBJECT CONTRACT", "IMMUTABLE CAMERA CONTRACT", "IMMUTABLE ENVIRONMENT
CONTRACT" and "NON-NEGOTIABLE CONTINUITY RULES" ("Never add another ..., change ...,
switch to first person, move ..."), then the still or moving sentence, a sentence for the
direction held, and the actions held. The second is the one run here on our village.

**The controls** (the arcade and the reference app):

- Start in this order: the picture, wait for it to be taken in, a seed, the attention
  window `small`, the description, the turning speed (2.1), then start.
- One description for each chunk of the model's work, sent when a chunk completes.
- The attention window goes to `large` while moving or acting and back to `small` at rest.
- Movement keys hold their value: every "forward" is paired with an "idle".
- Sideways movement is turned into steering, in the words as well ("do not slide
  sideways"). Forward is the steadiest direction.
- Looking, leaning and jumping go through camera-pose: three small steps a chunk, sent by
  one sender, with a sentence in the description that says the same thing.
- A way back to the first frame is always offered: reset, the same picture and words,
  start.
- A frame is compared with the first one every few chunks, as a gauge shown to whoever is
  testing.
- Nothing is asked of a new world in its first seconds: input sent then is dropped.

## How ABot World Halo is driven, from its reference app

- A first frame (cropped to fill 832 by 480), and up to five pictures of the character in
  the order head, left, right, front, back.
- A scene in one paragraph of this shape: "A [look] [place] at [time], seen in third
  person: a [character] walks a [path]. [What is around, near to far]. The light is ...,
  the mood ...". Its own examples include a painted one.
- Walk and turn are held keys of -1, 0 or 1. An action is held by name, or `custom` with
  a description, for about three seconds a tap.
- The scene can be changed while it plays, and reads best when it stays the same place
  ("the same moor, at night").
- Every change takes effect from the next chunk, about 0.43 seconds.

## What follows

A browser that can receive live video is needed before ABot World Halo or Genie 4 can be
judged, and before the feel of any control can be. Two are possible: the maker's own
phone, with the page sending back what it showed; and a browser in a machine this session
can drive. That choice is the maker's.
