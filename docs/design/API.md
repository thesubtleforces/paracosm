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

```toml
[api]
port = 8787                             # on this machine only
site = "https://play.example"           # where the web build lives; used in links on cards
origins = ["https://play.example"]      # the web addresses allowed to call the API
min_app_version = "1.0.0"               # an older app is told to update
```

It listens on `127.0.0.1`. The one way in from outside is a tunnel that ends there, so the
box has no open port; `paracosm doctor` fails if the API is set to listen anywhere else.
Behind the tunnel every connection comes from this machine, and the address the tunnel
names (`CF-Connecting-IP`) is believed only then.

## Signing in

There are no passwords.

| Way in | How it is proved | Gives |
| --- | --- | --- |
| A device | The app makes a long random secret the first time it runs and keeps it in the phone's keychain. It shows the secret to sign in. The game keeps only a hash of it | An account of its own, and a table of its own |
| Telegram | Inside Telegram a Mini App is handed data signed with the bot's token. The signature and its age (a day at most) are checked | The Telegram account, to look at: the table view and the home screen. Play stays in the chat |
| A code | `/link` in the player's Telegram chat gives a code, good once and for ten minutes. Typed into the app, it folds the app's account into the Telegram one | One account on both |

A session token is random, lasts 30 days, and is stored only as its hash: a copy of the
database signs nobody in. Deleting an account ends its sessions.

**Joining accounts.** The app's account is folded into the Telegram one: its sign-ins, its
table, what it bought, its plan, its passport and its keepsakes become the Telegram
account's, and the seats it held in its own stories are rewritten. The cost ledger and the
event log keep the old id, which now names nobody. A paused account cannot be joined to
another. Stories stay where they were begun: the app's on the app, the chat's in the chat.

## Routes

Everything is JSON. Every route but the first four needs `Authorization: Bearer <token>`.

| Route | What it does |
| --- | --- |
| `GET /v1/health` | Whether it is up, its version, and the oldest app it will talk to |
| `GET /v1/art/<world>/opening.jpg` | A starter world's own picture. Nothing else is served as a file |
| `POST /v1/session/device` `{install, source}` | Sign in as a device. `source` is the start code that brought them, as after `/start` |
| `POST /v1/session/telegram` `{init_data}` | Sign in from inside Telegram |
| `POST /v1/session/end` | Sign out |
| `GET /v1/home` | The shelf, the story in progress, today's Daily, the plan, the news |
| `POST /v1/turns` `{id, kind, …}` | Make a move, and wait up to 25 seconds for its turn |
| `GET /v1/turns/<id>` | The same turn again, by the id the app gave it |
| `GET /v1/feed?after=<seq>` | The table's turns in order after the last one the app has |
| `GET /v1/table` | The story's standing: quest log, sheet, bag, places |
| `POST /v1/link` `{code}` | Join this app account to a Telegram account |

A move is one of four kinds: `start` (with an optional `payload`), `tap` (with the `data`
of the choice tapped), `text` (words), or `command` (a `name`, and words if it takes any).
A command is anything the game answers in Telegram: `passport`, `saves`, `board`, `plans`,
`daily`, `feedback`, `deletemydata`. The app needs no route of its own for any of them.

### A turn

```json
{"id": "the-move-0001", "seq": 7, "status": "done", "at": 1800000042.5,
 "reply": {"kind": "scene", "text": "…", "dice": "🎲 Agility: d20(13) + 1 = 14 vs Routine 11: success",
           "status": "Chapter 1 of 3 · 1 of 2 lamp faults found · 3 hours until the ship reaches the reef",
           "goal": "", "hero": "", "hint": "", "say": "…or do anything. Just type it.",
           "title": "", "stats": "", "pin": "", "aside": false, "toast": "", "media": "", "url": "",
           "choices": [{"key": "1", "label": "Climb to the lamp room", "emoji": "🪜", "url": "",
                        "data": "c1:7:1"}]}}
```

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

### The feed

A table's turns in order. The app keeps the `seq` of the last one it has and asks for what
came after. That is how it picks up what the game says unasked: the card after an ending,
a picture that was drawn behind a scene, how the Daily went.

### What the app is never given

The plan behind a story: its truth, its hidden objectives, its endings before they are
reached. The table view is built from the same state the player's own commands read.

## Limits

- 16 KiB a request, 60 requests a minute from one address, 6 new sign-ins a minute from one
  address, and the game's own limit of 20 moves a minute for one player.
- An app older than `min_app_version` is answered 426 and nothing else, except the health
  check, so that it can say why.
- A browser may call the API only from the sites named in `origins`.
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

That last concurrency test found a real fault. When several new players asked for a seat
in the same instant, as app installs can, all but one were put in the waiting line
although the day had seats left. Asking for a seat is now one step.

## Not built

- **The 200-chat drill with app clients in it.** The drill still drives Telegram chats
  only. The tests above cover the app's path at a smaller size and with crashes.
- **Purchases.** Apple's purchases arrive with the iPhone build.
- **Sign in with Apple, and Apple's device check.** They arrive with the iPhone build.
- **Keeping pictures.** A picture in the feed is the vendor's own link, which the vendor
  deletes after a day. Art worth keeping needs a store of our own.
- **Bringing a Telegram story into the app.** Joining accounts moves the plan and the
  passport. A story stays where it was begun; `/saves` gives a copy of it as text.
- **A group table in the app.** Tables are Telegram's.
