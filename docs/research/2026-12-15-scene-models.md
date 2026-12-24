# Which model should run a step-inside scene, and how to drive it

*15 December 2026. Read from the video vendor's public cookbook
(`reactor-team/reactor-cookbook`, at `6d98f8c`), its reference apps
(`reactor-team/create-reactor-app`, at `9f989d6`), its documentation and its API's own
model list. Tested with 26 short runs with nobody watching, for $8.08 of the seed
budget's media line. Nothing here was seen on a phone. The last part, on HappyOyster, is
read from Alibaba Cloud Model Studio's own reference for the model, its price list and
the two browser kits as published; nothing in that part has been run.*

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
| HappyOyster Adventure | 2.78 c | A walkable world from one picture and a paragraph; the moving picture comes from Alibaba Cloud, whose model it is, not through the vendor | Yes (corrected: see the last part) | Yes | Not run |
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
areas, snow and sky, are where the picture gives first. Orbis, LongLive and PixVerse are
not for this: none of them both starts from the story's own picture and walks. This
note first put HappyOyster in that list too. That was a misreading, corrected below.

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

## The maker's pick: HappyOyster Adventure

On 15 December the maker played each of these models on the vendor's own site and said:
"Happy oyster had the best feel." That is the one test this note could not make, and it
decides the question. The maker also pointed at the model's own reference, at Alibaba
Cloud Model Studio, whose model it is.

**A correction.** The table above first said HappyOyster does not start from our picture,
and that is why the first pass set it aside. Its own reference says the opposite: a
starting picture is required. The vendor's version of it sits on top of the same service.

One outside measure, read as a search excerpt only and not as a paper: a benchmark of
eighteen such models (StreamEval, arXiv 2610.28402) puts HappyOyster Adventure first for
picture quality and for stability, and near the bottom for following instructions.
LingBot World 2, the model the first scene ran on, is near the bottom of the first two.

### Two ways to buy it

| | Through the vendor in use (the reseller) | Direct from Alibaba Cloud Model Studio |
| --- | --- | --- |
| Price | 2.78 c for every second a session is open, the building of the world included | 2.83 c for every second of video shown (US Virginia and Beijing; 3.08 c in Singapore), 0.7 c for a world, nothing for a failure |
| A 60-second scene | about $2.92 (the scene, and about 45 seconds of joining and building) | $1.70 |
| A 90-second scene | about $3.75 | $2.55 |
| A 120-second scene | about $4.59 | $3.40 |
| Who builds the world, and when | After the tap, with the meter running: about half a minute, at most two. The vendor's example has the page do it; as built here the game sends the word to build with the start, and the page builds only if that was not taken | The game's server, beforehand, by an ordinary web request. The tap only joins |
| Can the game's server see a scene | No. A scene's state is told to the page alone | Yes: running or not, its seconds, and why it failed |
| A recording | None | Every scene, as a video file, and once more with the player's key presses drawn on it |
| It stops by itself | Only when the game ends the session | At the length asked for, by its own server: 60, 90 or 120 seconds |
| What the player's page is handed | A token that reaches one session | A ticket that opens one scene once, and a copy of the key that lasts thirty minutes at most |
| The browser kit | `@reactor-models/happy-oyster` 1.0.1, MIT | `@happy-oyster/js-sdk` 0.1.5, Alibaba's own licence |
| Needs from the maker | Nothing new | An Alibaba Cloud account, a workspace in US (Virginia), and a key |

By either way the moving picture goes from Alibaba Cloud's video service straight to the
phone, at 480p. The vendor's own page calls its version "a control plane".

Three things follow from the right-hand column, and they are why it is the better way:

1. **It can be tested.** The first scene was built blind, and it showed. Direct, every
   scene anyone plays on the account can be fetched afterwards, with the key presses
   drawn on it. Through the vendor there is nothing to fetch, and the page's word is all
   there is.
2. **The game keeps its own rule.** A credit is spent only when the vendor itself says
   the scene ran. Through the vendor in use, HappyOyster offers the server no such word.
3. **It costs about a third less,** because the building is not on the meter.

One thing weighs the other way. The copy of the key that the page is handed can do
whatever the key can, on any model, until it runs out. So the key has to be one that
reaches this model and nothing else. Model Studio allows that when a key is made
("Permission: Custom", then "Access Model Scope"), and the copy inherits the limit. An
address limit must not be set on it: the copy inherits that too, and a player's phone
would be refused.

### What a scene would cost against its price

A scene's writing and its still are about ten cents on top. The single scene is priced at
$4.99 (250 Stars), of which the game receives $3.25 on Telegram and $4.24 on iPhone.

| Length, bought direct | Costs | Kept on Telegram | Kept on iPhone |
| --- | --- | --- | --- |
| 60 seconds | $1.80 | 45% | 58% |
| 90 seconds | $2.65 | 18% | 37% |
| 120 seconds | $3.50 | a loss | 17% |
| 60 seconds, through the vendor | $3.02 | 7% | 29% |
| *Today's scene, 90 seconds on LingBot* | *$0.80* | *75%* | *81%* |

It is four times LingBot's price a minute. An earlier draft of this note put a
60-second scene through the vendor at $2.50 and then $2.60: it counted half a minute of
building and left out the seconds a page takes to join. With 45 seconds for both, which
is what the game now assumes until a real scene is measured, it is $3.02.

With two such scenes a month Architect keeps 27% in a typical month on Telegram (it was
50%), and 7% with every allowance used. Bought direct, or with one scene a month, it is
back near where it was (`docs/design/PRICING.md`). Nothing here is on sale, so nothing
has to be decided today.

### How a scene is made, bought direct

All of it is ordinary web requests from the game's server, to
`https://{workspace}.us-east-1.maas.aliyuncs.com/api/v2/apps/happyoyster-1.0-adventure/openapi/v1`.
Every answer is `{"code", "message", "data"}` with HTTP 200, and `code` 0 is success.

| Step | Request | With | Notes |
| --- | --- | --- | --- |
| Build the world | `POST /worlds` | The key | `prompt` (2,000 characters at most), `perspective` (`third_person` or `first_person`, required), `firstFrameImage` as an address or the picture itself (JPG, PNG or WebP, under 6 MB, wider than tall by 1.5 to 2.0). Answers with the world's id |
| Wait for it | `GET /worlds/build-status` | The key or a copy | Every three to five seconds until `ready` or `failed` |
| A ticket | `POST /worlds/get-travel-credential` | The key | One scene, once, within thirty minutes |
| A copy of the key | `POST /api/v1/tokens?expire_in_seconds=…` | The key | One to 1,800 seconds |
| The scene begins | `POST /travels/enter-travel` | The page, through the kit | The ticket and the length: 60, 90 or 120 seconds |
| Watch it | `GET /travels/status` | The key or a copy | `init`, `pending`, `running`, `failed`, `completed`; the actions this world offers |
| End it early | `POST /travels/end` | The key or a copy | The answer carries the seconds of video shown |
| The day's scenes | `GET /travels` | The key | Each with its world, its state and its seconds |
| The recording | `GET /travels/artifacts` | The key | After `completed`: the video, and the video with the controls drawn on |

What it says when it cannot: `403004` (the words broke its content rules), `403005` (the
picture looked like someone's property), `403007` (the model is not switched on for the
account), `403008`, `429001`, `429002` and `500001` (no room just now: a wait, not a
failure), `401010` and `401011` (a stale or used ticket). A scene that fails names why:
no machine could be had, no picture reached the page within thirty seconds, or its own
content check stopped the picture part-way.

### How a scene is steered

Three things are sent together, about 24 times a second at most: where to walk
(`Front`, `Back`, `Left`, `Right` and the four diagonals), where to look (`Mouse_Up`,
`Mouse_Down`, `Mouse_Left`, `Mouse_Right` and the four diagonals) and one action (`Jump`,
`Attack`, `Crouch`, `Sprint`). A held control is sent again and again for as long as it
is held, and `None` is sent on release: the kit repeats nothing by itself. Each world says
which actions it has: two to four for the character, and up to three for the place from a
fixed list (a door, a horse, a bicycle, a motorcycle, a car and its lights and horn,
cover). The page asks before it shows a button. There is no pause, and nothing can be
typed to it once it has begun.

**Corrected on 24 December.** The paragraph above gives the four actions as the kit
spells them. A world does not list them that way. The model maker's reference for a
running world (its "query travel status" page, read 24 December) gives, for version 1.0:
`characterActions`, "usually two to four action IDs for the current character" from
`dash`, `jump`, `crouch`, `attack`; and `environmentActions`, zero to three from a fixed
pool (`ride_horse`, `ride_bicycle`, `ride_motorcycle`, `enter_exit_car`, `open_close_door`,
`take_cover`, and `car_light` and `car_horn` only beside the car). The kit's own code maps
`Jump`, `Attack`, `Crouch` and `Sprint`, spelled exactly so, to the keys Space, J, K and L,
and sends any other word as it is. Four names on each side: `dash` is taken here to be
the kit's `Sprint`, which is an inference and not something either document says. The
kit's reference also says a command is refused with `10010001` when "a movement,
rotation, or interaction parameter is invalid".

The same reference now describes a version 1.5: a world's length may be set anywhere from
60 to 600 seconds, a resolution may be chosen, the application supplies the action
buttons itself, and a sentence can be sent to a running world ("free-text instructions"),
with a status for each that says when it was applied. Version 1.0 refuses such a sentence
(`409000`). Which version the vendor in use serves was not found out.

### How it is written for

Its own guide gives two rules, "whatever is in the scene is what you get to play with"
and "whatever reaction you want, write the reaction out too", and five points:

1. The view first: "Third-person view: …" or "First-person view: I …".
2. Who is played: what they are and how they look. This decides how they move.
3. What is in their hands.
4. Who or what stands against them, and how it reacts when struck, with the effect seen.
5. Anything to be used must be in the picture.

The vendor's guide for the same model adds an order (the kind of picture, then "You are
…", then the place, then what moves, then the look), three to six things named again and
again, no "no" ("a negation supplies its noun"), one thing that moves by itself, and a
close on plain photographic terms. Both say the words must describe the starting picture.

### The browser kit, as published

`@happy-oyster/js-sdk` 0.1.5 (9 October) with its core 0.1.0 and Alibaba's video library
`aliyun-rtc-sdk` 7.3.4: about three megabytes before packing, not counting what the
video library brings with it.

- **Its licence is Alibaba's own.** It may be used "solely to integrate and call its
  public interfaces in your own applications", and passed on only "as an integral and
  non-separable part of your own application". A built page is that. This repository is
  public and holds the built pages, which is the same bundle in a second place; whether
  that is within the words is a question for the maker, and the kit can be fetched when
  the game is installed instead if it is not.
- It publishes a silent sound track and "never falls back to the real microphone", so a
  player is not asked for one.
- It sends its own maker figures about the connection (delay, errors), through
  `service.happyoyster.com`.
- Its maker can switch an old version off from afar. The page has to say so plainly when
  that happens, and the game's checker has to show it.
- On iPhone the video must be marked to play in the page. One scene at a time. Fifteen
  seconds are allowed for the picture to arrive.

Bought through the reseller, the page uses the reseller's own kit,
`@reactor-models/happy-oyster` 1.0.1 (MIT), which wraps the same video library
(`aliyun-rtc-sdk` 7.3.3) and publishes the same silent sound track: it asks for no camera
and no microphone. What the built pages carry of it, and under what licences, is in
`app/THIRD-PARTY-NOTICES.md`. Two things found on reading it, on 15 December:

- **The video library states no licence in its package**, and the built pages, which this
  public repository holds, include it.
- **It carries its own copy of an old HTTP library** (axios 0.21) inside its file. The
  package manager's audit lists it as three "high" findings. Nearly all concern a server,
  or need another fault in the same page; nothing here can replace the copy, because the
  build does not use the one the package manager installs. Direct or through the
  reseller, a page that shows this model carries it.

## What is not known

- **Nothing in the last part has been run.** Not by this build, by either way.
- How long it takes to open an Alibaba Cloud account and switch the model on, and how
  many scenes at once a new account is allowed. The reference names a limit and gives no
  number.
- Whether a scene that nobody joins is still recorded. If it is, scenes can be looked at
  from this session, which cannot receive live video. If not, a real browser is needed:
  the maker's phone, with the recording fetched from here afterwards.
- Why a scene's link opened inside Telegram does not play. The kit's video library has
  its own check for what a browser can do, which the page can ask before anything is
  started or spent.

## What the maker chose, and what was built

On 15 December the maker chose **the reseller now and Alibaba Cloud later**, and a scene
of **60 seconds**. An Alibaba Cloud account could not be opened that day: it asked for an
identity check, and nothing in the build waits on it.

The scene was rebuilt on the model the same day, in two halves.

- **The game's half.** A world is written to the five points in the model maker's own
  order and form, and its still is drawn from the same parts, from close behind the hero.
  The game starts the scene with the still handed over and the word to build sent with
  the start. It counts a world as playing when its page holds a picture, because the
  vendor keeps no recording of one. The daily check now tells the game's own scenes from
  any other use of the account. `paracosm walks try` opens a ready-made place, painted or
  as a photograph.
- **The page's half.** The reseller's kit, two sticks for two thumbs, Jump and Sprint,
  and a button for each action the world names. It builds the world itself if the model
  knows of none when it joins, and says so.

How it was checked: the engine's whole suite and the app's, against stand-ins built from
the vendor's documentation and its example app; and a real browser that plays a stand-in
world with two thumbs at once, then opens a second scene with the vendors' real code
running and nothing off the game's own address let through, to see that a scene which
cannot be joined says where it stopped.

**None of it has been run for real.** Four things the first real scene will show, and
where to read each:

| Not known | Where it will show |
| --- | --- |
| Whether the vendor acts on the word to build that the game sends with the start | `paracosm walks`: a scene whose page had to build the world says so |
| How many seconds a scene is really held for, and so what it costs | The same line: seconds at the vendor, and the cost |
| Whether a page's token may hand over a picture, which the page needs only in that fallback | The page's own line, if it stops at "building" |
| Whether the picture plays in the phone's own browser, upright and on its side, and how the sticks feel | The maker's phone. Nothing here can receive live video |

A failed start on this model can cost as much as a scene, so the page now looks at
where it was opened before it trades its pass, and stops inside a chat app's own browser
to offer the way out (`docs/design/WALK.md`, "Before the pass is traded"). What that
goes by was read from Telegram's published source for its iPhone and Android apps, the
same day: its browser cannot be told by its name on either, and is told by an object it
gives every page.
