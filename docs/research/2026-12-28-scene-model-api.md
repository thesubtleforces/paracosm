# The scene models: what they can do today, and what the game uses

28 December 2026. The maker asked whether the scene model's API had been read as closely
as Telegram's, "to make sure we're taking advantage of all the capabilities", and then:
"Make sure you read all canonical development materials." It had not been: the last close
read was on 15 December, with one correction on the 24th. This is that read, done again
from the sources as they stand today.

**The short answer.** No, the game was not using everything, and one thing was broken.

- **Broken, and now handled.** The vendor retired the model the walked scene runs on, on
  27 December. A scene on it cannot be started. The game went on offering one to every
  player whose story ended. It now notices, says so, and stops offering that kind.
- **A replacement exists, at twice the price.** The new walked world (version 1.5) has
  sound, can be told things while it plays, lasts up to ten minutes and is recorded. Through
  the reseller a 60-second walk costs about $5.50, where the old one cost about $2.80.
- **The scene the maker chose is not affected.** The directed last act runs on a model the
  vendor still serves, at the same price. But the game left four things it offers unused,
  and did nothing on purpose about a fifth, its sound.
- **A good deal more is on offer only when the model is bought from its maker**, not through
  the reseller: a scene scripted beat by beat with voices and a narrator, reference pictures
  that hold a face, a recording of every scene, and the walked world at about a third of the
  reseller's price.

What was built is under "Built". What the maker chose is under "Review 14".

## What was read

Everything here was read in full unless it says otherwise. Nothing was run at the vendor
except read-only questions to its catalogue, which start nothing and cost nothing.

| Source | What | As of |
| --- | --- | --- |
| The reseller's kit the page uses | `@reactor-models/happy-oyster` 1.0.1: its guide and its type definitions | 25 November (still its newest) |
| The reseller's base kit | `@reactor-team/js-sdk` 3.5.0: its guide | 20 November (still its newest) |
| The reseller's kit for the new walked world | `@reactor-models/happy-oyster-adventure-1-5` 0.1.1: guide and types | **New, 22 December** |
| The reseller's kit for a speaking character | `@reactor-models/happy-oyster-acting` 0.1.2: guide | 25 November |
| The model maker's own kit | `@happy-oyster/js-sdk` 0.3.0: guide, types, and a line-by-line comparison with 0.1.5 | **New, 23 December** |
| The reseller's live catalogue | Every model's state and price, and the newest command list of each of the four HappyOyster models | 28 December |
| The reseller's documentation | HappyOyster overview, reference, prompt guide and release notes; retirements; billing; limits; content rules; recordings; sessions; the platform's release notes. Its tutorial, sign-in page and questions page were searched, not read end to end on the 28th, and were read in full on the 29th with the rest of the reseller's pages: its kit's reference (the class, its types, its events, its React parts, the typed kits), tracks, commands and messages, file uploads, stepped sessions, the pages of its three other models, and every entry of its release notes | 28 and 29 December |
| The reseller's reference app | The HappyOyster template in `reactor-team/create-reactor-app`: its guide, its guide for coding agents, and the code for all four modes | **Changed 22 December** |
| The cookbook the maker named | `reactor-team/reactor-cookbook`: eight changes since 11 December, none about these models. It now says the per-model examples live in the reference app above | 27 December |
| The model maker's documentation | All 67 HappyOyster pages at Alibaba Cloud Model Studio: its user guide, the four model pages, the overview, and the references for Adventure, Directing and Acting. The Android kit's two pages and the iPhone and web kits' references were not read in full on the 28th. They were on the 29th: they are where the maker says how a pause is meant to be used | 28 and 29 December |
| The model maker's own example app | `Future-Living-Lab/happyoyster-sdk-demo-web` (a public repository, last changed 23 December): its guide, all of its code, and its small server with that server's own reference pages | **Read 29 December** |
| The registry the kits are published in | Every published version of the reseller's kit for this model: 1.0.1 of 23 September is still the newest | 29 December |

## What changed at the vendor since 15 December

| When | What |
| --- | --- |
| 22 December | The reseller added **Adventure 1.5** (`reactor/happy-oyster-adventure-1-5`) and marked Adventure 1.0 as deprecated |
| 22 December | The reseller's reference app was rebuilt around 1.5, and gained the speaking character |
| 23 December | The model maker published its kit 0.3.0, for version 1.5 |
| 27 December | **Adventure 1.0 was retired.** A new scene on `reactor/happy-oyster-adventure` is answered `410 Gone` |
| Unchanged | The directing model, its command list (3.3.3) and its price ($0.035 a second). The kit the page uses. The base kit |

The reseller gave five days' notice in three places: its list of models, a header on every
scene it started on that model (`Deprecation: true`), and its own pages. The game read none
of them. No scene was started in those five days, so the header was never even sent to it.

## The four kinds of scene, today

| | The last act, directed | A world to walk in, 1.5 | A speaking character | A world to walk in, 1.0 |
| --- | --- | --- | --- | --- |
| The reseller's name | `happy-oyster-director` | `happy-oyster-adventure-1-5` | `happy-oyster-acting` | `happy-oyster-adventure` |
| State | Served | Served, new | Served | **Retired** |
| What the player does | Taps one of the story's acts; a sentence is sent and the scene shows it | Walks and looks, jumps, sprints, picks things up, plays one of eleven actions | Nothing with their hands: a person faces them and speaks | Walked and looked |
| What it can be told while it plays | A sentence at a time: an action, a camera move, a change of scene, a new person | A sentence that changes the scene (weather, light, what is in it), not the character | What the person does or says next | Nothing |
| Sound | The model maker's guide describes voices and ambient sound. The reseller's page lists none. **Not known** | Yes | Yes: the person's voice | None |
| Length | Three minutes at most | 60 to 600 seconds | About three minutes of playing | Two minutes at most |
| Pause | Yes, and rewind | No | Yes | No |
| Kept between scenes | The built world | The built world | The built character (about two minutes to build, once) | |
| Recorded by the reseller | No | **Yes**, picture and sound | No | No |
| Shape | Wide | Wide | Tall by default, for a phone held upright | Wide |
| Price through the reseller, a second of session | $0.035 | **$0.055** | $0.0278 | $0.0278 |
| Price from the model maker, a second of picture shown | $0.049 (480p), $0.078 (720p), and $0.014 an instruction | $0.028 (480p), $0.042 (720p) | $0.028 (480p), $0.042 (720p) | |

The reseller charges for every second a session is open, the 30 to 45 seconds of building
included, and the same whatever the picture's size. The model maker charges for the seconds
of picture shown, and a fraction of a cent to build.

| One scene | Through the reseller | From the model maker |
| --- | --- | --- |
| The last act: built, up to 45 seconds of waiting, 20 of the act | About $2.80, $3.85 at most | About $3.20 at 480p, $5.10 at 720p |
| A 60-second walk on 1.5 | About $5.50 | About $1.70 at 480p, $2.55 at 720p |
| The old 60-second walk | About $2.80 | |

A walk bought on its own is sold at $4.99, of which Telegram passes on $3.25 and Apple
$4.24. On 1.5 through the reseller a walk costs more than it brings in.

## The scene the maker chose, against everything its model offers

The directed last act (`docs/design/WALK.md`). "Used" means in the game today.

| The model offers | Used? | |
| --- | --- | --- |
| An opening picture used as the first frame | Used | |
| A steady camera, an ordinary telling, 720p | Used | The reseller charges the same for 480p and 720p, so 720p is right |
| A sentence that makes something happen | Used | One actor, one action, one outcome, as both guides say |
| **Sound** | **Nothing done on purpose** | The kit plays a scene's sound through a player of its own, and where a browser keeps a page silent it starts the sound at the next tap. The page said nothing of sound, offered no way to turn it off, and told the game nothing of it. Whether a directed scene has sound through the reseller is not known. See "Sound, corrected" |
| **The timeline of what it was told**: when the scene took a sentence, and the seconds in which it shows it | **No** | The game gives an act a fixed twenty seconds. The model says when it is shown. This is also the answer to "how long after the tap does she move?", which the first try was going to find out by eye |
| **Pause, and resume** | **No** | Today the moment waits because its words say so. The model maker's own guide asks for a story in which no silence lasts two seconds, so the words may not hold it. A pause would. It takes about three seconds each way, and the picture's last frame has to be kept by the page |
| **A telling with few events** (`narrative`: Calm) | **No** | The game asks for an ordinary telling. For a moment that must wait, the calm one is the better fit by the maker's own description of it |
| Rewind | No | "See it again" is possible. It costs seconds, and the tap is already the answer |
| The world, kept | No | A scene that failed to start is built again from nothing, at about $1.20 a time. A second try could open the place already built |
| Chapters the model names, each with a still | No | A still of the act as it played, for the ending. Not known whether a short scene gets any |
| A second and third picture to hold a face | Not through the reseller | The model maker takes up to six. The game keeps a face for the hero and for everyone met |
| A script, beat by beat | Not through the reseller | See below |
| A recording | Not through the reseller | The model maker keeps one of every scene |

### Sound, corrected

The first version of this note said the page "asks for silence", because it creates its
picture muted, and that the kit "then turns sound on by itself". Both halves were read
off the wrong thing. Reading the kit's code line by line for the build showed this:

- The kit hands the page's picture a stream with **no sound in it**. The mute on that
  picture does nothing either way.
- The sound is played by a player the kit makes for itself, which the page never sees.
- When a browser refuses to play it (most phones do, until the page is touched), the kit
  waits for the next click or touch anywhere on the page and starts it then.

So a scene's sound was never being silenced by the game. What was missing was smaller:
the page did not say that a tap brings sound, could not turn it off, and told the game
nothing of it. That is what was built (`docs/design/WALK.md`, "Sound").

## What is on offer only from the model maker

The maker chose "Reactor now, Alibaba later" on 15 December, and could not open the account
that day. These are what "later" would buy.

- **A scripted scene.** Up to 45 beats of about four seconds, each with what happens, what
  is said and by whom, the camera (thirteen moves, three shot sizes, seven cuts), and up to
  six people or creatures with a look, a place in the frame, a voice and a reference
  picture. One of them can be a **narrator**: a voice with no body. The whole script can be
  replaced while the scene plays, which is how a tap would choose its ending.
- **A recording of every scene**, with or without a watermark.
- **The game's server can tell the scene what happens**, where today only the page can.
- **The walked world at about a third of the reseller's price.**
- **A kit for the iPhone app itself.** It needs the microphone's permission, because it
  holds the line open that way. The page in the browser does not.

## Built

**A model the vendor retires is noticed, said, and no longer offered**
(`engine/src/paracosm/media/retired.py`).

- Noticed three ways: the vendor's list of models, read a few times a day; its notice on a
  scene it started; and its refusal of a scene.
- Said once to the maker for each: when it is going, with where the vendor gives the date,
  and when it is gone, with the one thing to do. `paracosm walks` says it whenever it is so.
- A scene whose model is gone is not offered. A story that ends carries no "Step inside"
  button to a scene that cannot open. Scenes as a whole stay open, because the other kind
  runs on a model of its own.
- A player who already held a built scene is told what they were always told when one
  cannot start, and nothing is taken from them.

**A scene's sound has a button, and the maker is told how it stood**
(`app/src/lib/sound.ts`; `docs/design/WALK.md`, "Sound"). Built after "Sound,
corrected", above.

**The four things the maker asked for in Review 14**, each in `docs/design/WALK.md`
under "More of what its model offers":

| Asked for | Built | One command |
| --- | --- | --- |
| Sound | A button for it, "Tap for sound" on a page nobody has touched, and `paracosm walks` says how the sound stood and when the scene showed the act | |
| A pause, held ready | The model's own pause holds the moment, asked for by the page and ended at the tap, with the last frame kept on the screen meanwhile. Off as shipped | `paracosm set scenes.hold pause` |
| Keep a clip of the act | The player's browser records the act and the game sends the clip to their chat, keeping nothing | `paracosm set scenes.keep_clips false` to record nothing |
| Cheaper second tries | A later start of the same scene opens the place the vendor kept, and builds nothing. The maker's own test scene does on every try after the first | `paracosm set scenes.keep_places false` to build afresh every time |

## Review 14 (28 December 2026)

| Asked | The maker's answer |
| --- | --- |
| Which scene should stories have, now that the walked one's model is retired? | The last act. Nothing changes for players until the maker has tried one (`paracosm walks try act`) and turned it on (`paracosm set scenes.at decision`). No walk |
| Which of the four unused things should be added to the last act? | All four: sound, a pause held ready, a kept clip of the act, cheaper second tries |
| Buying the model from its maker directly (a scripted scene with voices and a narrator, faces held, every scene recorded)? | "I will try the account again." When the maker says the account is open, the scripted last act is built for them to try beside this one |
| A speaking character? | After launch |

## Read in full on 29 December, and what it changed

The owner asked that every canonical page be read. Two readers went through what had
been searched and not read end to end (above), and the model maker's own example app.
What follows is what that changed in the game. The rest confirmed what was built.

| Found | Where | What was done |
| --- | --- | --- |
| A sentence given during a pause is kept by the maker's phone kits until the scene runs again, and the call answers "not accepted" meanwhile. The web kit sends it at once and does not pass on whether the model took it | The iPhone kit's reference; the web kit's own code | **The page's order was wrong for a scene held by the pause, and is changed.** It told the scene its sentence and then let it go on. It now lets it go on and tells it once it runs. A scene held by its words, as the game ships, was never affected |
| After a pause has held, the maker's Android kit waits out three seconds before it lets the scene go on: its servers are still putting the paused scene away. The web kit does not wait | The Android kit's guide | The page waits them out itself |
| The reseller's "payment required" answer has three causes and does not say which: no credit, a key that has reached its own spending limit, billing never set up. Adding credit does not lift a key's limit | The reseller's page on limits | **The game named only the first.** Its three messages to the maker now say all three, with what puts each right |
| Each sentence in a scene's timeline has the model's own word for how it stands. The maker lists the words for its newer world model only | The example app's server reference | The word is carried to `paracosm walks` as it came. The first real scene will show what the words are |
| The maker makes four videos of every finished scene (plain, watermarked, with the sentences shown, and both). They are fetched with the account's main key | The example app's server reference | Nothing: through the reseller that key is the reseller's. It is what "every scene is recorded" means under "What is on offer only from the model maker", and why the page records the clip itself |
| A scripted scene is exactly 45 steps of about four seconds, three minutes in all, with at most six people, each with a voice and a picture, and a narrator. It takes no sentences while it plays. Its steps can be rewritten while it plays, by the game's server | The example app's server reference | Written into the tracker's item for the scripted last act: a tap would rewrite the steps still to come |
| A scene can be wound back to a step, about four seconds apart, and goes on from there | The web kit's reference | Left: nobody has asked to see an act twice. It needs a paused scene, so it would cost a pause and a going on |
| The maker's example app has no button for sound, holds nothing on the screen while paused, does not pause when its page is hidden, and has no handling for a browser inside another app | Its code | Nothing to copy. The page does each of these itself |
| The reseller's kit for this model has not changed since 23 September. The model maker's own kit has moved two versions on since, and the maker can switch an old kit off from afar | The registry; the web kit's reference | Nothing can be done from here. A page whose kit is switched off says so by the kit's own code (`10010002`) in what `paracosm walks` shows |

Where the pages disagree with each other, the game does not lean on either side:

| | The game |
| --- | --- |
| Whether a page that leaves ends its scene (the reseller's kit reference says a page that joined a scene by its name leaves it running) | Ends every scene itself, from the server |
| Whether billing starts when a scene is made or when it is ready | Books what the vendor reports for each scene |
| Whether a sentence is taken during a pause (the web kit: yes; the iPhone kit: kept until running) | Tells the scene only when it is running |

## Looked at and left

| What | Why not |
| --- | --- |
| Moving to the model maker's newer kit in the page | The reseller's kit carries its own copy (0.1.3) and is the reseller's to update. The model maker can switch an old copy off from afar; the page already says so plainly when that happens |
| Typed instructions from the player | The maker chose buttons only, "when the tech is perfected" |
| First person | The story's pictures show the hero. A scene that hides them loses the one face that is the player's |
| The reseller's kits for native apps | The scene opens in the browser by design. Showing it inside the iPhone app is after launch |
| The other scene models the reseller added (an avatar from one photograph, a lip-synced take) | Neither is a place in a story. The maker played every model on 15 December and chose this one for its feel |
| Stepped sessions, encoded frames | For robots and batch work |

## Not known until something is run

- Whether a directed scene has sound through the reseller.
- Whether the moment waits, how soon an act is shown, and how closely it follows its sentence.
  These were already the questions of the maker's first try.
- Whether the reseller really answers `410` as its pages say. The game goes by the list of
  models as well, so it does not depend on it.
- Anything on 1.5. Nothing of it was started.
- Whether the model pauses and goes on as its kit's code says, and how the picture looks
  across the join. Whether three seconds' rest after a pause is enough on the web, as it
  is in the maker's Android kit.
- What words the model uses for how a sentence stands in a directed scene.
- Whether a kept place opens again, and whether it plays the same opening shot.
- Whether a phone records a scene well while it plays it, and what a clip recorded by
  Safari is. Chromium's was run for real: see `docs/design/WALK.md`, "A clip of the act,
  kept".
