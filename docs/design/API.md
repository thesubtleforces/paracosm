# The app's API

The app talks to the same engine as Telegram, through the same per-table queues. The API is
a second front end, not a second game: a move made in the app goes through the same nine
turn steps, and everything the game can say in Telegram (the passport, the shelf, the
board, plans, the Daily) it says to the app in the same words.

Code: `engine/src/paracosm/api/` (`sessions.py`, `front.py`, `server.py`). It is built on
the standard library alone, like the rest of the engine, so the one-command install still
installs nothing.

## Switching it on

Set a port under `[api]` in the config and restart. Without one the game has no API.
On a server, `paracosm site <address>` does this and sets up the tunnel
(`docs/launch/RUNBOOK.md`, "The site").

```toml
[api]
port = 8787                             # on this machine only
site = "https://play.example"           # the address the tunnel gives it; used in links
min_app_version = "1.0.0"               # an older app is told to update
ios_url = ""                            # the App Store address, once there is one
# pages = ""                            # serve no pages from here (or a path: another build)
# origins = ["https://other.example"]   # other web addresses allowed to call the API
```

It listens on `127.0.0.1`. The one way in from outside is a tunnel that ends there, so the
box has no open port; `paracosm doctor` fails if the API is set to listen anywhere else.

The port is the game's alone. If another program on the machine already holds it,
`paracosm site` takes the next free one and points the tunnel there, and says so. A game
started on a port it cannot open stays up on Telegram and tells its maker in the chat;
`paracosm doctor` says the same. (Found on the maker's own machine, where another service
held 8787: the game could not start, and the port was moved by hand.)
Behind the tunnel every connection comes from this machine, and the address the tunnel
names (`CF-Connecting-IP`) is believed only then.

## The pages beside it

Every address that is not under `/v1/` is a page of the app's web build, served by the
game itself (`engine/src/paracosm/api/site.py`). The build is plain files made ahead of
time and committed in `site/`. They are read into memory once, at start, and a request is
answered from that list and from nothing else: a path that is not on the list is never
looked for on disk, so no request can climb out of the folder.

- `/story` and `/story/` are `story.html`; `/` is the front page; an address with nothing
  at it gets the build's own not-found page, with a 404.
- A file with its contents' fingerprint in its name (`/_expo/static/...`, `/assets/...`)
  is kept by the browser for good. A page is checked each time, and answered with 304
  when the browser already has it.
- Pages are sent with `Referrer-Policy: same-origin`, so that a start code or an
  invitation in a page's address is not passed on to another site.
- Only GET and HEAD read a page. Pages have their own limit (600 a minute from one
  address) and do not use up the API's.
- Because the pages and the API share an address, the pages need no permission to call
  it. `origins` is only for pages hosted somewhere else.

## Signing in

There are no passwords.

| Way in | How it is proved | Gives |
| --- | --- | --- |
| A device | The app makes a long random secret the first time it runs and keeps it in the phone's keychain. It shows the secret to sign in. The game keeps only a hash of it | An account of its own, and a table of its own |
| Telegram | Inside Telegram a Mini App is handed data signed with the bot's token. The signature and its age (a day at most) are checked | The Telegram account, to look at: the table view and the home screen. Play stays in the chat |
| A code | `/link` in the player's Telegram chat gives a code, good once and for ten minutes. Typed into the app, it folds the app's account into the Telegram one | One account on both |

A session token is random, lasts 30 days, and is stored only as its hash: a copy of the
database signs nobody in. Deleting an account ends its sessions.

**The device door ships shut.** A browser cannot prove that it is one device and not a
thousand, and nothing yet proves it for a phone either. So until the maker opens the app
(`paracosm switch app_devices on`), a new install may sign in only with an invitation
that is still good. `paracosm invite new` prints the same invitation as two links, one for
the chat and one for the app and the site. An install that already plays here is never
shut out by the door closing. Telegram's own sign-in is not affected: inside Telegram the
web build is each player's table view from the first day.

Who may *play* is a separate matter and stays the doors' business (`[access] mode`, the
waiting line, the daily number of new players), for the app as for Telegram.

**Joining accounts.** The app's account is folded into the Telegram one: its sign-ins, its
table, what it bought, its plan, its passport and its keepsakes become the Telegram
account's, and the seats it held in its own stories are rewritten. The cost ledger and the
event log keep the old id, which now names nobody. A paused account cannot be joined to
another. Stories stay where they were begun: the app's on the app, the chat's in the chat.

## Routes

Everything is JSON. Every route but the first five needs `Authorization: Bearer <token>`.

| Route | What it does |
| --- | --- |
| `GET /v1/health` | Whether it is up, its version, and the oldest app it will talk to |
| `GET /v1/site` | What the site's front page says to anyone: the bot's address, the App Store address, whether the app is open to new installs, and `words`: the page's own words from the game's catalogue (`opening`, two lines that have already begun a story; `welcome`, the Game Master's greeting; `word`; `promise`; `promise_more`; `plain`). A page and a chat begin the same way because they read the same file |
| `GET /v1/art/<world>/opening.jpg`, `GET /v1/art/<world>/hero-<n>.jpg` | A starter world's own picture, and the face of the nth of its ready heroes, counted from one. Nothing else is served as a file, and no face for a hero the story does not have |
| `GET /v1/face/<story>/<name>.jpg` | The face of someone a story's hero has met, drawn on this machine from the story's plan. It needs no sign-in: its name is made from the words it was drawn from, which no player is shown, and the address is sent only to someone whose story has introduced that person. Not found for any other name, and for every name while `faces.people` is `off` |
| `GET /v1/map/<story>/<name>.jpg` | A story's map: one picture of the places its plan lists, drawn on this machine. It needs no sign-in: its name is made from the words it was drawn from, which no player is shown, and the address is sent only to someone playing that story. Not found for any other name, and for every name while `maps.drawn` is `false` |
| `POST /v1/session/device` `{install, source}` | Sign in as a device. `source` is the start code that brought them, as after `/start` |
| `POST /v1/session/telegram` `{init_data}` | Sign in from inside Telegram |
| `POST /v1/session/end` | Sign out |
| `GET /v1/home` | The shelf, the story in progress, today's Daily, the plan, the news |
| `POST /v1/turns` `{id, kind, …}` | Make a move, and wait up to 25 seconds for its turn |
| `GET /v1/turns/<id>` | The same turn again, by the id the app gave it |
| `GET /v1/feed?after=<seq>` | The table's turns in order after the last one the app has |
| `GET /v1/passport` | Every ending this player has found, the ones still to find in stories finished once, and what was kept |
| `GET /v1/table` | The story's standing: quest log, sheet, bag, places. Its clock comes as numbers and as the words the line under every scene says it in (`words`: "1 hour until the ship reaches the reef"). Each hero's five strengths come as numbers (`stats`) and as lines to read (`strengths`: what comes most easily first, each `{stat, value, what}`, where `what` is the strength in plain words), with the words that stand over them in the view's own `words.strengths`. `story.map` is the story's map, or null for a story whose plan lists no places: `art` (the picture's address, under `/v1/map/` for one drawn on this machine and under `/v1/kept/` for one drawn for this story alone; empty where there is none), `places` (each `{x, y, found}`, where it lies as shares of the picture's width and height, with `name` and `here` only for a place the story has come to), `found`, `of`, and the words under it (`words`: "3 of 6 places found"; `here`: "You are here: The lamp room"). A screen with no picture to show lists `story.places` instead, as it always did |
| `GET /v1/table?at=<table>` | The same for a group's table, for a Telegram player seated at it. Anyone else is told there is no such table, in the same words as when there is none |
| `POST /v1/link` `{code}` | Join this app account to a Telegram account |
| `POST /v1/hero` `{id, sentence, agree}` | Make a hero of the player's own from a sentence. It is a move at the player's table like any other (`command`, `hero`), with an `id` of its own, and takes the same road: sent twice with one id it is made once. `agree: true` says the button pressed was the one that says "I am 18 or over" (see `words.hero.agree`). Answers `{hero, words, ask}`: the hero, or `null` and the Game Master's word on why not. `ask` is what the game asks back, if anything: a list of `{label, answer}`, shown as buttons under `words` (today one question: is an age they gave their own, or the hero's?). The answer is sent here too, as `{id, answer}` in place of a sentence, and is answered in the same shape. A session that came in through Telegram is answered as for a turn: the chat is where `/hero` is said |
| `GET /v1/kept/<story>/<name>` | A picture the game keeps beside one of the player's own stories: the one it opens on, the one it ends on, a chronicle's, and the face of someone met that was drawn for that story. With `hero` in place of a story, the face of the player's own hero. Theirs alone, and marked so that nothing between the game and their app may hold a copy |
| `GET /v1/push` | Whether the game tells phones anything, whether this phone has asked to be told, and whether its player asked for reminders |
| `POST /v1/push` `{address, reminders}` | This phone may be told: the address its maker gave it for notifications. `reminders: true` asks for reminders in the same breath |
| `POST /v1/push/off` | This phone is to be told nothing, and its address is deleted |

A move is one of four kinds: `start` (with an optional `payload`), `tap` (with the `data`
of the choice tapped), `text` (words), or `command` (a `name`, and words if it takes any).
A command is anything the game answers in Telegram: `passport`, `saves`, `board`, `plans`,
`daily`, `feedback`, `deletemydata`. The app needs no route of its own for any of them.

### A turn

```json
{"id": "the-move-0001", "seq": 7, "status": "done", "at": 1800000042.5,
 "reply": {"kind": "scene", "text": "…",
           "dice": "🎲 Climb to the lamp room: needed 10, rolled 13. It works.",
           "roll": {"what": "Climb to the lamp room", "stat": "Agility", "chance": 70,
                    "rolled": 13, "rolled_text": "13", "needed": 10, "works_from": 7,
                    "works": true, "verdict": "it works"},
           "status": "Chapter 1 of 3 · 1 of 2 lamp faults found · 3 hours until the ship reaches the reef",
           "goal": "", "hero": "", "hint": "", "say": "…or tell me what you'd rather do.",
           "place": "The lamp room", "named": ["Aldous Brine"],
           "title": "", "stats": "", "endings": null, "pin": "",
           "aside": false, "toast": "", "media": "", "url": "",
           "pictured": false, "of": 0,
           "choices": [{"key": "1", "label": "Climb to the lamp room", "emoji": "🧗",
                        "kind": "climb", "url": "", "data": "c1:7:1", "chance": 70,
                        "risk": "harm"}]}}
```

`place` is where the story has just come to, to be said over the scene: it is set on
the opening and on a scene that has moved, and empty while the story stays. `text` comes
in paragraphs, a blank line between them. `named` is the words in `text` that are the
name of someone the scene introduces, where each is first said and in the order they
come: a screen sets them a little heavier. Under an
ending, `hint` is the Game Master's line on it: for a story from the shelf, how many
endings it has and how many of them this player has found.

The same count is sent with that ending as numbers, for a screen that draws it:
`"endings": {"found": 1, "of": 3, "words": "1 of 3 endings"}`. The app draws one small
arch for each ending the story has and lights the ones found, with `words` and `stats`
beside them, and leaves `hint` out there, because `hint` would say the count a second
time. `endings` is null on every other reply, and under the ending of a story that is
not on the shelf or has one ending: there `hint` is the Game Master's plain line and is
shown. Only the endings the story's own plan has are counted. A plan is written again
now and then, and an ending found under an earlier plan stays in the passport without
being counted toward the ones there are to find today.

**Who can be played.** Each story on the shelf (`worlds` in `GET /v1/home`) comes with
its ready `heroes`, in the story's own order, and with its `look`, which the app wears
while it asks who will be played:

```json
"heroes": [{"name": "Ilse Brandt", "concept": "the bell-ringer's apprentice", "best": "Wits",
            "means": "Ilse is best at Wits: sharp eyes, quick thinking.",
            "look": "a slight woman of twenty-three in a heavy wool coat, …",
            "face": "/v1/art/silent-bell/hero-1.jpg", "data": "c1:0:start:silent-bell:0"},
           {"name": "Matthias Roth", "…": "…", "data": "c1:0:start:silent-bell:1"}]
```

`best` is the name of what they do best, and `means` says it in a sentence with what
that strength is in plain words: the app shows it by the button for the one chosen.

**A hero of the player's own** stands last in every story's `heroes`, with `"own": true`
and a `data` that begins the story as them (`…:start:silent-bell:99`). Where their plan
draws faces they have a `face`, at `/v1/kept/hero/<name>`: one of the game's kept
pictures, fetched signed in and refused to anyone else. `"coming": true` says it is still
being drawn, and the shelf is worth reading again in a moment (the game says so for two
minutes at most; the app looks six times over eighty seconds). It was drawn on the game's
machine, margins and all, as the people of a story are: a screen shows it a little larger
than its arch (`faces.ZOOM`), where a story's own heroes ship trimmed. They
are made by `POST /v1/hero` from one sentence, and the shelf is read again to see them.
The words for it are in `words.hero`: `yours`, `write`, `write_again`, `make`,
`write_ask` and `placeholder`. For a player who has yet to say they may play under the
terms now in force, `make` is worded to say it ("Make them (I am 18 or over)") and
`agree` is `true`: the app shows the button in the game's words and sends `agree: true`
when it is the one pressed. What the game says about a hero is said in that answer, and
is left out of the story's page (`GET /v1/feed`). An app that sends none of this is shown
the story's own people as before.
`data` is what choosing that hero sends as a tap: the story begins with them in it. It
always names them, the first as much as any other. The story's own `data` names nobody:
sent from the app it begins the story as its first hero, which is what an app too old
to ask sends. (In a chat the same button begins a first story in one tap, and from a
player's second story on is answered with "Who will you be?" and a button for each
hero. The game never asks an app's player: the app has asked already.) A number after
the story that names nobody in its cast is read as the first. `best` is the one thing they do best, as it is
written; `face` is empty for a hero whose face was never drawn; `look` is what a screen
reader is given in place of the face. `words.hero` holds what the screen says, each with
a blank for the app to fill: `{count}`, `{stat}`, `{name}`. A story with one ready hero,
and any story of a game too old to send `heroes`, begins at one tap in the app too.
The hero's `face` and `look` are sent again with their sheet (`heroes` in
`GET /v1/table`), where the hero is one of the story's ready ones.

**The people a story has met** are sent with its table (`people` in `GET /v1/table`), in
the order they were met, and nobody the story has not introduced is among them:

```json
"people": [{"name": "Aldous Brine",
            "who": "the keeper of the light",
            "where": "Met: The lamp room, chapter 1",
            "face": "/v1/face/drowned-light/0123456789abcdef0123456789abcdef.jpg"}]
```

`name` and `who` are the story's own words for them, as the scene that introduced them
said. `who` is at most 80 characters and ends where one of its parts does: a longer one is
cut at a comma and never inside a phrase. `where` is empty for a story begun before that
was kept. `face` is empty where
there is none to show: someone the narrator brought in on the way, a plan written before
looks were asked for, a face not drawn yet, or a player who is not shown faces
(`faces.people`, in `docs/design/MEDIA.md`). It is a path under `/v1/face/` for a face
drawn on this machine, or under `/v1/kept/` for one drawn for this story alone, which is
asked for with the player's sign-in. The scene that introduces someone says so (`met` in
its reply: each with `name` and `who`), and every answer to `GET /v1/feed` carries the
faces there are of those met so far (`faces`: a name to a path), so that the story
screen can show one under that scene.

**A story's own colours** are sent as `look`: with the story on the shelf (`open` in
`GET /v1/home`), with its table (`story` in `GET /v1/table`), and with every answer to
`GET /v1/feed`, which the story screen asks for after each move, so that the screen
changes its colours as another story begins. The feed sends the story's picture with
them (`art`, a path under `/v1/art/`, or an empty string for a story with none): the
story opens under it and ends under it. The scene a story opens on is the one whose
reply has a `goal`; that reply's `title` is the story's name, as an ending's `title` is
the ending's. The picture the game sends after an opening is an item of its own in the
feed, as it is a message of its own in a chat; the app draws it over the opening and not
a second time below (`docs/design/APP.md`).

```json
"look": {"ground": "#0F1B2B", "surface": "#182842", "line": "#2A3F60", "text": "#EAF0F6",
         "muted": "#9FB0C4", "accent": "#F2C879", "on_accent": "#1A1508", "light": false}
```

`ground` is the page, `surface` a card or a button on it, `line` a border, `text` and
`muted` the words, `accent` what can be tapped and what is the player's, `on_accent` the
words on a button of that colour. `light` says the page is a light one with dark words.
Every set has been checked before it is sent: each pair that is set as words on
something keeps a contrast of 4.5 to 1 or better. `look` is null when the story has no
colours of its own, or its set fails that check: the app's quiet look.

`GET /v1/passport` sends the passport as things to draw. `endings` is each ending found
once, the newest first: its own name (`title`), its `story`, and that story's picture
(`art`) and colours (`look`) where the story is on the shelf. `unfound` is each shelf
story finished at least once with endings still to find: how many are `left`, and `data`,
which begins that story again when sent as a tap. `found` and `of` count endings found
against all there are: the ones found, plus the endings each story on the shelf has
today that this player has not reached. An ending found under an earlier plan of a story
is one found and keeps its arch; it is not counted toward the endings that story has
today (`left`). A story on no shelf adds what was found of it and no more. `keepsakes`
is what was kept, the newest first and one for each story: the thing (`item`), its
`story`, and that story's picture and colours (`art`, `look`) where it is on the shelf.
`to_keep` is each story on the shelf that nothing is kept from yet (`story`, `art`,
`look`): the app draws an empty place for each, so that the collection shows what is
still to be had without saying how to have it. `words` is what the screen says:
`kept_how` says what a keepsake is, and `kept_none` goes under an empty place. Nothing in
it says which ending is left, and no ending's hidden id is sent.

`GET /v1/home` sends the shelf's words in `words`, in the order they are said: `welcome`
(the Game Master, at length to someone new and in a line to someone who has played),
`shelf` (what the stories are, and the question), `adults` (the age line, plain), and
`word` (what stands under the name). Nothing stands above the welcome. Each story in
`worlds` carries its own two lines as `hook`, which the app sets under that story's name
on its card: until 20 December two lines of a story stood at the head of the shelf, with
nothing to say whose they were.

- **`dice`** is the roll as a chat shows it, and **`roll`** the same roll as numbers, for
  the app to draw: what was tried, in the words of the choice or of the typed move
  (`what`, which the app sets over the die; `stat` and `chance` are still sent, and are
  what an app shows for a game too old to say what was tried), the face the die landed on (`rolled`), the lowest face that works at
  all (`works_from`) and the lowest that works cleanly (`needed`). From `works_from` up
  to `needed` the roll works at a cost. `roll` is null where nothing was rolled, or the
  player has asked for the dice to be hidden.
- **A choice says what a player should know before tapping it:** `chance` is the chance
  in a hundred that it works for this hero (null: it is not rolled for), and `risk` what
  it costs if the roll goes against it, in the player's words (empty: nothing).
- **A choice says what kind of thing it is.** `kind` is one word from a fixed list, for
  the app to draw: `look`, `search`, `read`, `think`, `talk`, `persuade`, `trick`, `trade`,
  `go`, `climb`, `run`, `sneak`, `steer`, `fight`, `guard`, `heal`, `use`, `make`, `open`,
  `rest`; `other` for anything else; and two that only the game gives, `decide` (a
  decision a finale puts) and `refuse`. It is empty on the game's own buttons, which the
  app knows by their `key`, and on a choice of a story begun before choices had kinds.
  `emoji` is what a chat shows beside the same choice. The app shows no emoji.

- **`status`** is `done`, `pending` (answered with 202: ask again for the same id),
  `stale` (the choice belonged to a scene that has passed) or `refused` (the doors are
  closed to this player, or they are sending too fast; the reply says which, in the
  game's own words).
- **The id is the app's.** Asking twice for the same id returns the same turn, whether the
  first request was answered or not. That is what makes a lost connection or a crash
  harmless: the app asks again.
- **A choice carries what to send back.** `data` names the scene it belongs to, so a tap on
  an old scene is told from a tap on this one, as in Telegram.
- **`kind: "media"`** is a picture, a clip or a voice note: `media` says which and `url`
  where. They arrive as items in the feed.
- **A scene says when a picture of it is being made, and the picture says which scene it
  is of.** `pictured` is true on a scene, an opening or an ending that the game has asked
  for a picture of. `of` on a picture is the `seq` of the scene it was made for (0 for a
  piece that is of no one scene, such as a chronicle's chapter, and for a turn written
  down before the game said). With the two, the app sets a picture over its scene and
  keeps the picture's place from the moment the scene arrives, so that nothing moves when
  the picture does ([APP.md](APP.md), "A scene under its picture"). Two things the app
  relies on: the game shows a picture only while its scene is still the one on screen, so
  a scene that said `pictured` and is no longer the newest will get none; and a picture's
  turn always comes after its scene's. `pictured` is said only at a table of the app's
  own. Inside Telegram a picture is a message in the chat and no turn of the feed, so no
  scene in that feed says one is coming.

### The feed

A table's turns in order. The app keeps the `seq` of the last one it has and asks for what
came after. That is how it picks up what the game says unasked: the card after an ending,
a picture that was drawn behind a scene, how the Daily went.

With them, `now`: the time by the game's own clock, the clock each turn's `at` was read
from. How long ago a scene was told is then the same on every device, whatever its own
clock says. The app uses it to stop looking for a picture that is long overdue.

### What the app is never given

The plan behind a story: its truth, its hidden objectives, its endings before they are
reached, and the people in it whom no scene has named yet: not their names, not how they
look, not what they want, not their faces. The table view is built from the same state
the player's own commands read. The one thing of the plan's that reaches a player is the
face of someone they have met, which is drawn from how the plan says that person looks.

## Limits

- 16 KiB a request, 600 requests a minute from one address, 6 new sign-ins a minute from
  one address, and the game's own limit of 20 moves a minute for one player. One person
  playing quickly asks about forty times a minute, and one address is often several
  people (a household, an office, a phone network), so the first is room for a dozen of
  them. It was 60 until 16 December 2026, which two people at one address could reach
  between them.
- An app older than `min_app_version` is answered 426 and nothing else, except the health
  check, so that it can say why.
- A browser may call the API from the game's own pages, and from another site only if
  it is named in `origins`.
- Nothing about a request is written to the service's log.

## What the tests show

`engine/tests/test_api.py` runs the real server on a local port and talks to it over HTTP.

- A story played from the shelf to its ending, and the card after it found in the feed.
- The same id asked for twice returns the same turn; a choice from a scene that has passed
  plays nothing.
- **A crash at each of the seven steps of a turn**, then a new process over the same data:
  the app asks again with the same id and is given one turn, with the dice that were
  rolled before the crash.
- Six app installs and six Telegram chats playing at once, each shouting a word of its
  own: no word reaches another install or another chat.
- Two installs never see each other's stories; one cannot play the other's choice.
- Data signed by Telegram names its user; data that was altered, signed by another bot's
  token, missing its signature or more than a day old names nobody.
- A code joins an app account to a Telegram one, once, and the app's story is still
  playable afterwards.
- With the device door shut, a new install is refused and no account is made for it; an
  invitation lets one install in and stays spent; an install that already plays is not
  shut out.
- A group's table is shown to the two players seated at it, each with their own hero
  marked, and to nobody else: not to a Telegram user with no seat, not to an app install,
  not for a made-up name.

The drill (`paracosm drill --apps 50`, `engine/src/paracosm/tools/drill_app.py`) plays
phones through this API beside the Telegram chats, at size and with crashes: 200 chats and
50 phones in the full run. Each phone's feed must hold every scene its table wrote exactly
once and nothing any other table wrote; a move asked for twice must be one move; and what
the game holds of each buyer's plan must be what the purchase provider holds, whether its
notice came once, twice, late, never or forged. With one phone answered from another's
table on purpose, it fails.

That last concurrency test found a real fault. When several new players asked for a seat
in the same instant, as app installs can, all but one were put in the waiting line
although the day had seats left. Asking for a seat is now one step.

## Not built

- **Apple's device check.** Proof that an install is one real iPhone needs a real iPhone
  to make it. Until then `paracosm doctor` warns while the device door is open, and a
  day's new players from one connection are capped.
- **Bringing a Telegram story into the app.** Joining accounts moves the plan and the
  passport. A story stays where it was begun; `/saves` gives a copy of it as text.
- **Playing a group table in the app.** Tables are played in Telegram. The app shows a
  group's table (quest log, map, every hero) to the players seated at it.
