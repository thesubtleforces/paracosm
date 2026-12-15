# Stepping inside: how a scene works

When a story ends, its player can step inside its last place: about ninety seconds of
walking around in it, in a browser, with a few things to do there that are taken from the
story. Nothing seen there changes the story.

A scene is run by a video vendor (Reactor) that bills by the second, so it is the one
thing in the game where somebody else's meter is running. The design follows from that:
**every part of a scene's life is the engine's to decide.** The page that shows it
decides nothing.

What the vendor's own pages say, and what was run for real, is in
[`docs/research/2026-12-14-step-inside.md`](../research/2026-12-14-step-inside.md).

It ships switched off: `paracosm walks on` opens it.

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
   the moving picture, a pad to walk and look with, up to four things to do, a clock
   counting down, and a way to leave.
5. Back in the game: "You are back. The story is as you left it."

## The rules, and where each is held

| Rule | How | Tested by |
| --- | --- | --- |
| A scene is built from what its player saw, never from the story's hidden plan | The writer is handed the title, the place, the last scene, the hero's look, the art style and the journal (`media/walk_scene.py`) | A marker planted in the hidden plan appears in nothing sent to a model or to the vendor |
| Every word bound for the vendor passes the hard lines and the rating, and holds no name | Each part is checked as a picture's prompt is; names are replaced by looks | `tests/test_walk_scene.py` |
| A link opens once, and only its buyer can make one | A pass is made by a tap from the signed-in buyer, kept only as a hash, and traded for the page's own token in one statement | A used, stale, replaced, made-up or raced pass is refused |
| The vendor's key never leaves the engine | The page is handed a token that reaches that one scene | The key is in nothing the page is sent (unit tests and the browser test) |
| Nothing is taken until the scene is playing | A credit, or one of the plan's scenes, is spent when the vendor's own recording shows the scene playing. Where the vendor keeps no recording, the page's word is what there is | A scene that never begins costs its player nothing; a page that lies about when it began gains nothing |
| A scene someone is watching is not ended because its record is late | The recording runs behind the picture. A scene not yet recorded is ended forty seconds after it was started, unless its page is showing a picture: then the recording has thirty seconds from that first picture to show it too (`record_seconds`). Nothing is taken in that time, and how far the record ran behind is logged with each scene that starts | `test_a_scene_its_page_is_showing_is_given_time_for_the_vendors_recording`; a page that only says it shows one is ended when that time is up |
| A scene that does not play says how far it got | Its page tells the game which of five steps it has reached (joining, joined, the model has its picture and words, the model has begun, a picture is on the page) and the vendor's own short code for whatever is in the way. Only a step from that list and a code of that shape are written down: never an error's own sentence. When the game ends a scene it also notes how the vendor had it | `test_a_page_says_how_far_it_got_and_that_is_all_it_may_say`, and the browser test |
| A scene stops at its time however the page behaves | The engine ends it at ninety seconds, when its page goes quiet, or when its player leaves. A watcher with a thread of its own does this, and picks scenes up again after a restart. Behind that, the vendor ends it by itself at a length set when it was made | An engine restarted mid-scene; an engine that stays down |
| A page that asks twice starts one scene | Asks to begin are taken one at a time, and each is read again when its turn comes: a second tap or a reload finds the scene its first ask began. No new pass is made for a scene that has begun | Two asks from one page in the same moment; a pass asked for after the scene began |
| Marked as playing and paid for in one step, and closed by what is true of it | The watcher and a leaving page can each read a scene a moment before the other writes. Each write is made only if the scene is still the run its writer read, and a scene is read again, booked and closed in one transaction | A look that finds the recording after the page has left; a scene closed from a copy read before it played |
| Nothing runs at the vendor that the game does not hold | A run is written down in the same step as its scene is given it. Every twenty seconds the watcher looks for a run that no scene names: it is ended, and booked to the game and to no player. A cutscene's run has no scene, so it is taken for one only after half an hour | A scene taken from its page while it was being started; a run with no scene; a vendor that cannot be reached |
| A short line | Scenes beyond the places free wait in the order they asked, and are told how many are ahead. A busy vendor is a wait, not a failure | `test_scenes_beyond_the_places_free_wait_in_order` |
| The books | Each scene is booked at the seconds the vendor reports times the vendor's listed price | The ledger against the stand-in vendor's own count |
| The vendor's count is set beside the game's, once for each day | Sessions and seconds for the day, model by model. If the vendor counted clearly more, scenes are closed and the maker is told the day and both counts. A day is checked once, however often the game starts; a day that began before this machine held the vendor's key is never judged; and a difference the maker has answered (`paracosm walks on`) does not close scenes again. An account that anything besides the game uses will trip it on each day it is so used | `test_a_machine_new_to_scenes_is_not_judged_on_what_its_account_did_before`, `test_a_day_is_checked_once_so_a_difference_answered_does_not_close_scenes_again`, and for real on the maker's own machine, where the first version of it closed scenes at every restart |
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

- **building.** A job. The top writer makes the scene's parts; code checks them and adds
  the camera's sentences, word for word from the vendor's guide; the picture service
  draws one wide still. Both are kept beside the story, so a second scene of the same
  story is the same place and is not written twice.
- **ready.** Said at the table. The tap makes a pass.
- **entered.** The page traded the pass and asked to begin, a place was free, and the
  engine started the scene at the vendor: the still handed over, the description set, a
  token minted for that one session with a longest length. The vendor's meter is running
  from here.
- **live.** The vendor's recording shows it playing. Now it is paid for.
- **done.** Ended at its time, or by its player, or because its page went away. Booked.

## Three secrets, and what each can do

| Secret | Who holds it | What it can do | How long |
| --- | --- | --- | --- |
| The pass | Whoever was handed the link | Be traded, once, for a page's token | Two minutes |
| The page's token | That one browser tab | Ask for its scene to begin, say it is still there, say it has left | Until the scene is over |
| The vendor's token | The same tab | Join that one session at the vendor | A little longer than the scene |

None of them is the vendor's key, and none is a player's session. The pass is taken out
of the page's address as soon as it is read.

## The page

`app/src/app/walk.tsx`, in the web build only. The vendor's browser code is in one file
(`src/lib/projector.web.ts`) and in files of its own in the build, which no other page
asks for; `scripts/site.sh` and `scripts/ios-check.mjs` fail if that stops being so. An
iPhone build carries none of it: there a scene opens in the browser.

The page sends the description again as the player starts and stops walking, and adds a
sentence while something is being done, as the vendor's guide says to.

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
| A whole scene | about $0.80: 63 cents of the vendor's time, and the rest the writing, the still, and the seconds before the picture arrives | `config/econ.toml` |
| A start that comes to nothing | 14 to 28 cents, paid by the game | |
| Starts that come to nothing, per player | three a day, then none until tomorrow; the scene is kept | `media.toml`: `misses_a_day` |
| Scenes in a day, in all | $15, then they rest until tomorrow | `media.toml`: `daily_usd` |
| Scenes at once | four, and never more than the account's own limit less one | `media.toml`: `places` |

## The maker's commands

| To | Run |
| --- | --- |
| Give the game the vendor's key and open scenes | `paracosm walks on` |
| Open one yourself, on your phone, with no story behind it | `paracosm walks try` |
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
link, the command runs the first half by itself for three steps of the model with nobody
watching, reads the vendor's record of it back, and says each step that worked. It costs
about two cents, and it is booked and written down as a run of the game's own, so the
day's count beside the vendor's stays true. If a step fails it says which and what the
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
  vendor instead: about twenty seconds, moving from the scene's still to how the scene
  ends, for about four cents. The vendor runs it with nobody watching, and its recording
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
- The vendor's showpiece model, at fourteen times the price.
