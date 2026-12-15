# Stepping inside a scene: what the vendor's pages say, and what was run

*14 December 2026. Read from the video vendor's own documentation and public price list
that day, and run against its API with a key on a developer account. An earlier note,
[`2026-09-01-reactor-integration.md`](2026-09-01-reactor-integration.md), is the research
this builds on; where the two differ, this one is newer.*

The vendor is Reactor (reactor.inc). It runs video models that are steered while they
play. The game uses two: one that turns a still picture into a place to walk around in,
and one that turns a still into a clip that moves through a planned change.

## What the vendor's pages say

| Fact | Where it matters |
| --- | --- |
| The walk model (`reactor/lingbot-world-2`) costs $0.0070 a second, $0.42 a minute. The clip model (`reactor/helios`) costs $0.0017 a second. The showpiece (`reactor/genie-4`) costs $0.10 a second | A ninety-second scene is 63 cents of the vendor's time. A twenty-second clip is four |
| A session is billed from the moment it is ready until it is *terminated*. A connection that drops does not end it | The game ends every scene itself, and never leaves that to the page |
| A key is sent as `Authorization: Bearer rk_...` with `Reactor-API-Version: 1` | The key stays in the engine |
| `POST /tokens` makes a token for named models, bound to named sessions, with a longest session length. It lasts an hour by default and six at most, and works only on `/sessions` and `/clips` | The page is handed a token that reaches one scene |
| `POST /files` returns a file id and a signed address; the bytes are then `PUT` there with the same content type | How a still reaches the vendor |
| `POST /sessions` takes a model, file ids, a starting state and starting commands, and optionally a number of steps to run | A scene is started from the server with its picture and words already in place. A clip is run with nobody watching |
| `GET /sessions/{id}` gives its state and, once over, why it ended (`STOPPED`, `USER_REQUEST`, `MAX_DURATION_EXCEEDED`, `MODERATED`). `DELETE` ends it | The game watches and ends scenes with ordinary web requests |
| `GET /clips?session_id=` gives the recording as a list of pieces (HLS): 200 when ready, 202 while it is being written, 404 if none was kept, 410 if it is gone | The recording is how the game knows a scene really played, and how a clip is fetched |
| `GET /accounts/{id}/quotas`: five sessions at once on this account. `GET /accounts/{id}/sessions/stats` gives sessions and seconds for a day, model by model | The short line, and the daily check of the game's books against the vendor's |
| The walk model takes `set_image`, `set_prompt`, `start`, and four steering commands (forward and back, left and right, look left and right, look up and down). Its guide asks for a description in layers: the place, the camera, the movement, and what is happening, under about 2,000 characters, with landmarks pinned in a fixed form of words | What the writer is asked for, and what the page sends as the player moves |
| The vendor's browser code (`@reactor-team/js-sdk` 3.5.0) is about 1.3 MB as the page loads it | It is in files that only the scene's own page asks for |

## What was run, and what it showed

Everything below ran against the real vendor, the real picture service and real models,
from this build's own code unless it says "by hand".

**1. Three trial runs by hand, before any code** (12 cents).

- The walk model was started from a server with a picture and a description, told to
  run three steps, and left. It was ready in 1.7 seconds, ran 2.9 seconds by the
  vendor's record, and closed by itself. Its recording was fetched: 832 by 480, and
  its frames showed the still picture moving.
- A scene made ready and left with no viewer was reported `ACTIVE` at once, and was
  billed for the nine seconds it waited. **The state says nothing about whether anyone
  is watching.** The recording only grows once the scene plays.
- The clip model was given a still, a description, a second description to change to
  at step 4, and twelve steps. The session ran 23.4 seconds and left a 21.5-second
  recording, 640 by 384 with sound, whose frames showed the change.

**2. `paracosm walks on`.** The key was accepted; the account may run five scenes at
once; the price list was read ($0.0070 a second).

**3. The maker's test scene, in a real browser** (`paracosm walks try`, 14 cents).

- The page traded its pass, the game started the scene at the vendor with its still
  and its words, and the vendor's browser code joined it: it read the session, asked
  for the relay servers, made a connection and exchanged its terms.
- The picture never arrived. **This session's network refuses the vendor's relay**
  (a host named `turn.<region>.prod.reactor.inc`, on ports 3478 and 443), and there
  is no other way out for video. After sixteen seconds the vendor's code gave up, the
  page told the game, and said "The scene did not start. Nothing was taken for it."
- The vendor's record of that scene: closed, 19.26 seconds, "its player left". The
  game's: 19.3 seconds, $0.1351.

**4. A real story, and its scene** (about 45 cents).

- *The Silent Bell* was played through the app's own pages on real models to its
  ending: eight turns, thirty-five seconds. Its player was given the Architect plan
  half-way. The ending carried "Step inside".
- The scene was built in 28 seconds. The top writer took nine of them and five cents
  (982 tokens in, 770 out). The still was drawn at 16:9 (1360 by 768) for five cents.
- What the writer made, from the story's record alone: a subject ("the bell-ringer's
  apprentice", never her name), the belfry with its bell, its rope and its arched
  opening each pinned in the vendor's own form of words, how she stands and how she
  walks, and four things to do: ring the bell, strike the tuning fork, look to the
  peak, steady the rope.
- Opened from the app, the scene ran into the same network limit. Nothing was taken
  from the plan's two scenes.

**5. The daily check.** Run for the same day in a game that had seen one scene, while
the vendor had counted three (the trial runs were made by hand, outside it). The alarm
was raised and scenes were closed, as they should be.

**6. The longer clip, through the engine's own code** (4 cents). Twenty-nine seconds
from asking to a file. The vendor ran 23.2 seconds; $0.039 was booked at its listed
price. The file is 22.4 seconds, 640 by 384, with sound. Its frames show the still's own
scene, then its figure standing to ring the bell. Rewritten from the vendor's pieces
into one ordinary MP4 by `engine/src/paracosm/media/mp4.py`, it decodes to the same
pictures and the same sound as the recording, frame for frame, and plays in a browser.

## What the real runs put right

| Seen | Now |
| --- | --- |
| When the connection failed, the browser showed a black frame two pixels square and called it "playing". The page went live for an instant and told the game its picture was moving | The page counts a picture only when it has the size of one. The game had not believed it anyway: it reads the vendor's recording |
| The page leaving and the watcher's own look both found the scene over in the same moment, and its ending was written down twice | A scene is closed by whichever gets there first |
| The writer, asked for 500 characters, wrote more. Cut at a word, the last pinned thing read "at a fixed…" | A part that runs over is cut at a sentence's end, and the writer is asked for less |
| A pass a newer one had replaced said only that it had been used | It says where to get a fresh one |
| In the app, "your scene is ready" did not show until the screen was touched | After a move the story screen looks again by itself, six times over a minute and a half |
| A start that comes to nothing costs the game about fourteen cents and the player nothing | After three in a day, a player gets no more until tomorrow. The scene is kept |

Two more things that were learned and needed no change:

- The game's API allows one address sixty requests a minute. A scene's page asks about
  fifteen times a minute while it plays.
- **In this session the network's proxy replaces every credential sent to the vendor
  with the account's key.** So a page's token was never used as itself here. What a
  token can and cannot reach, and the vendor ending a scene at the length the token
  set, are as the vendor documents them and as the tests' stand-in models them; they
  were not seen on the real thing.

## What an independent review put right

After the real runs, the day's new code was read cold by a second reviewer, who was
given the code and not the conclusions above. It found thirteen things. Each was checked
against the code before it was believed, all thirteen held, and each is fixed, with a
test that fails without the fix wherever one could be written.

| Found | Now |
| --- | --- |
| A page that asked to begin twice in the same moment (a second tap, a reload) started two scenes at the vendor. The first ran on to the vendor's own limit with nothing to end it and nothing to book it | Asks are taken one at a time and read again when their turn comes: the second finds the scene the first began. The run is written down in the same step as its scene is given it |
| The watcher read a scene, asked the vendor, and wrote "playing, paid for" from what it had read. If the page left in that moment, the scene had been closed as one that never played: it was then marked playing for good with nothing at the vendor, and a credit taken | Marked and paid for in one transaction, and only if it is still the run that was read |
| A scene was closed by its caller's copy of it. A page that left having read it before it played closed a scene that had played, and been paid for, as one that never began | Read again, booked and closed in one transaction, by what is true of it then |
| Nothing looked for a run at the vendor that no scene held | Every twenty seconds the watcher does. Such a run is ended, and booked to the game and to no player, so the day's count beside the vendor's still agrees |
| The longer cutscene waited for its recording by asking again after the wait it was told. An empty answer names no wait: it would have asked again at once, without end | An empty answer is "not yet", with a wait of its own, and the waiting has an end whatever the answer says |
| A cutscene's job that ran past five minutes was taken for one whose process had died and was started again beside itself: two runs at the vendor, one of them unbooked, and two clips sent | A slow job says it is alive as it waits. The longer kind is tried once for a clip, and every run at the vendor is booked under its own name |
| The longer cutscene looked only at its payer's own budget line, and not at the day's limit on everything made | It is held to both |
| The converter joined a recording's pieces before asking how large the result would be. Pieces that each named the same bytes could ask for many times the memory of what was sent | All that the pieces name must be no more than the file holds, said before a byte is copied |
| `private-test.sh` looked for `useradd` and `runuser` where an ordinary user's commands are kept. Debian and Raspberry Pi OS keep them in `/usr/sbin`: the look said STOP, and `--apply` refused to begin, on the very machines it was written for | It looks where the administrator's tools are kept too, as the administrator it asks for would |
| In a terminal, `private-test.sh --apply` ends by becoming the game. Stopped with Ctrl+C, it looked again, found the game not running, and ended as if a step had failed | It says the game ran and has stopped, that everything is set up, and how to start it again |
| `start.sh` did not look at whether the download or its unpacking had succeeded. One cut short unpacks as far as it got, which can be far enough to hold the game's folder: it would have been put in place of a game that worked. A package manager that failed was said to have installed Python | The whole download or none of it, checked before unpacking. A failed install is said to be one |
| On the scene's page the vendor's word that it had begun was taken for the picture, with no look at the picture. A scene begun for a page that had already gone was not handed back. And the video element was handed its stream again at every redraw, once a second, which makes a browser load it afresh | The word counts only with a picture of a picture's size. A late scene is handed straight back. The stream is handed over once |
| In the drill, a scene's page counted itself as playing without reading the game's answer | It believes the answer |

The reviewer found nothing wrong in what a look-only run of `private-test.sh` does (it
changes nothing), and nothing that would give a wrong answer on Arch in particular. The
script has still not been run on Arch.

### And one the drill found, checking the fixes

Run at full size to check the fixes, the drill failed once in two runs, on something
older than any of them: "phone 10 was never shown 1 of its own table's turns as it went
along". It is in the app only.

A turn takes its place in a table's order when it is accepted. The app reads a table from
the last place it has. If something the game says unasked ("your scene is ready", an
answer from the maker, "the scene did not start") fails once, it is left unfinished until
the game next starts and picks it up. By then the player has played on and the app has
read past that place, so what the game said at last, in its old place, was never shown.
In a chat nothing was lost: a message arrives when it is sent.

Now, at an app's table, a turn that is not dropped for being late (the game's own, and
words for the maker) is given the next place in the order when it comes back after the
table has moved on. A small test shows it lost without the fix and shown with it
(`test_what_the_game_says_late_still_reaches_an_app_that_has_read_past_its_place`).

The first version of this fix moved every such turn, at every table, and the drill
failed it too: a chat's turns are numbered with none left out, and at a group's table a
round's dice are kept beside their turn's place. So it is narrower than that. Only at a
table that is read by place (the app's), and only a turn of which nothing has been
played: once dice are cast for a turn it stays where it is. A chat's turns keep their
places, as before (`test_in_a_chat_what_the_game_says_late_is_sent_then_and_every_turn_keeps_its_place`).

## What could not be shown here

- **The moving picture.** One tap on a phone settles it: `paracosm walks try`.
- A scene in Telegram's own browser, and in Safari on an iPhone.
- Telegram taking the longer clip's file. A chat is handed an ordinary MP4; that it
  shows it as a video is expected and untried.
- A token's own reach, as above.

## The first run on the maker's own machine (15 December)

The maker gave their game the vendor's key and tried a scene. Two things went wrong.

**1. Scenes closed again at every restart.** The daily check set the vendor's count for
the day before beside the game's own. The account's count for that day was the scenes
run from where the game was built; the game on this machine had run none. So the check
found the vendor ahead, closed scenes, and told the maker to run `paracosm walks on`,
which restarts the game, which made the check again. Two faults in it: it judged a day
from before this machine held the key, and it was made at every start. Fixed: a day is
checked once, a day that began before the key arrived is never judged, and a difference
the maker has answered is not raised again.

**2. With scenes opened another way, a link was made and the scene did not load.** Not
placed. The page hid every error the vendor's code reported, and `paracosm walks` showed
counts only. The vendor's reference was read again that day against the game's code:

| Read on 15 December | And the game |
| --- | --- |
| A file made with the key may be named by any session of the account until it expires | Does this: the still is made with the key and named by the scene |
| A token may start a session, and each session it starts is bound to it at once, so the same token can then read it and negotiate its connection | Does this: the scene is started with the token the page is then handed |
| A browser joins a session a server started by naming it, with a token bound to it | Does this |
| The walk model will not begin until it has a prompt and a reference picture. A refused command fails the call that sent it, with a short code (`no_image`, `no_prompt`). The vendor's own example waits for the model to say the picture is in before it starts | **Did not.** The page said "start" the moment the line was open, once, and ignored the answer |
| The model says what it has: `state` on joining, `conditions_ready` when a picture or words arrive | The page now reads these, starts when both are in, asks anyway after three seconds of silence, and asks again every few seconds until the model has begun |
| A recording's list answers "not yet" for a part the recording has not reached, and advances with the model's output | **Never measured.** The game ended any scene its recording did not yet show forty seconds after starting it. A scene its page is showing now gets thirty seconds from its first picture |
| The walk model's page gives its picture as 1664 by 960 at 48 frames a second | The run of 14 December recorded 832 by 480. Not looked into: the page takes whatever size arrives |

What was built so that the next try places the fault: the page tells the game how far
it got (a step from a fixed list and the vendor's short code), the page says the same
under "The scene did not start", `paracosm walks` and `paracosm report` list what
became of the last scenes, and `paracosm walks try` first runs the game's own half of a
scene for three steps with nobody watching, with the token used as itself, which could
not be done where the game was built.

None of this was run against the real vendor from where the game was built: it cannot
see the picture there, cannot use a token as itself, and any scene run there shows in
the maker's own daily check.

## What a scene costs

| Part | Cost |
| --- | --- |
| Ninety seconds at the vendor | $0.63 |
| The seconds between the scene being ready and its picture arriving (five to ten on a good connection) | $0.04 to $0.07 |
| The writing, by the top writer | $0.05 |
| The still | $0.05 |
| **A whole scene** | **about $0.80** |
| A start that comes to nothing (nineteen seconds here; forty at the longest) | $0.14 to $0.28, and at most three a player a day |

What these runs cost in all: $1.32 of the seed budget, on the lines for media tests and
prompt tuning.
