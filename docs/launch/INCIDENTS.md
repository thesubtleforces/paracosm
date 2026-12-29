# When something goes wrong

Find the line that matches what you see. Each answer is a command. Nothing here deletes
anything, and every step can be undone.

First, always:

```sh
paracosm status         # is it running?
paracosm health         # does it think it is all right? It names what is wrong
paracosm logs           # its last eighty lines
```

`paracosm logs` is where a turn that went wrong is written, as it happens: the turn that
failed, the scene a model wrote that was sent back, the model that did not answer. Each is
one line that begins with its name (`turn.failed`, `turn.over_budget`,
`turn.invalid_output`, `turn.fallback`) and says why. To see only what went wrong:
`paracosm logs -p warning`. Ordinary play writes nothing there.

If you need help from whoever built the game, `paracosm report` prints a summary that is
safe to paste: no keys, no ids, none of anyone's words. Its section "What went wrong"
counts the same things.

## The bot does not answer

| What you see | Do |
| --- | --- |
| `paracosm status` says it is not running | `paracosm start`, then `paracosm logs` if it stops again |
| It starts and stops at once, and the log says the checker failed | `paracosm doctor`. Its FAIL lines say what to put right. The game does not start while one stands |
| The log says another program is using the bot | Only one program can run a bot. Something else has its token: stop that program, or `/revoke` the token in @BotFather and run `paracosm takeover` with the new one |
| The log says the data volume is not mounted | The encrypted disk has to be opened after a restart: see "Two jobs done by hand" in `RUNBOOK.md` |
| It runs, but answers nobody | `/maintenance off` in your chat with it. If it does not answer you either: `paracosm restart` |
| It was down for hours | Nothing to do. When it comes back it finishes any turn that was half-done, once, with the dice already rolled, and every plan is given a day back for each day it was down |

## The site does not open

| What you see | Do |
| --- | --- |
| The address shows an error from Cloudflare | `paracosm logs tunnel`. If the tunnel is not running: `sudo systemctl restart paracosm-tunnel` |
| The tunnel runs and the page is still an error | The game is down: `paracosm status`, then the section above |
| The page opens and says the game cannot be reached | `paracosm doctor`: the line "app" says whether the game is listening and serving its pages |
| It worked, and stopped after you changed the domain | `paracosm site <the address>` again. It is safe to repeat |
| The button under a scene does nothing in Telegram | The bot's Mini App address in @BotFather must be the site's address, exactly |

## Notifications do not arrive on a phone

A notification is one of three fixed lines: you answered a note, a chronicle is ready, a
story is waiting. The game sends one only to a phone that asked, only while
`app_notifications` is on, and never to a player who used the app in the last two
minutes: what it would say is already in front of them.

| What you see | Do |
| --- | --- |
| Nobody gets any | `paracosm switch` and look at `app_notifications`. Then `paracosm doctor`: the line "notifications" says how many phones have asked, and names the last thing the push service refused |
| The checker says `InvalidCredentials` | The app's push key at Apple is missing or was revoked. In the app folder, `eas credentials` makes a new one. Nothing in the game changes |
| The checker says `UNAUTHORIZED` | You turned on push security at Expo. Put the access token it gave you in the keys file as `EXPO_ACCESS_TOKEN`, and `paracosm restart` |
| One player gets none, the rest do | Their phone said no, or they turned notifications off in the app's Settings. The game also lets go of a phone that Apple reports as gone; opening the app again puts it back |
| A player got one and found nothing new | They had the app open on another phone. What it was about is on the Story screen of the phone it was sent to |

## Players are waiting too long

```sh
paracosm stats --days 1
```

Look at "Replies". Half of all moves should be answered within a few seconds.

| What you see | Do |
| --- | --- |
| Slow for everyone, and `paracosm health` names a model | The model vendor is slow or down. The game falls back to its second model by itself. Nothing to do but watch |
| Slow only when many play at once | `paracosm set workers 48`. Each worker is one player mid-turn |
| "asked to try again" is climbing | Most often a model is timing out: `paracosm models --ping` shows which one answers. `paracosm logs -p warning` says why each turn was asked for again (the next section reads those lines) |
| `paracosm doctor` has a line "hidden reasoning" | One model is served by many hosts, and one of them is reasoning although told not to, which cuts scenes short. The game already asks for the scene again elsewhere and keeps away from that host for six hours. To keep away for good, add the line the checker names to `engine/config/models.toml` and restart. It first happened on 13 Dec 2026, a day after the same model had behaved |
| One player says the story is stuck | `paracosm desk` to read what they said. Their turn can always be played again: nothing is rolled twice |

## A player is told "I have dropped the dice"

That line (until 15 December 2026 it read "The story caught on something") means a scene
could not be told this time. The dice already rolled stand, and "Try again" asks for the
scene once more.

```sh
paracosm logs -p warning
```

Look for `turn.over_budget`: its `why` is the reason, and the lines just above it say
what each model did.

| What the log says | What it means, and what to do |
| --- | --- |
| `why=narrator: timeout`, or another word for a model that did not answer | Both of the narrator's models were slow or down at that moment. Trying again a little later works. If it keeps on: `paracosm models --ping` |
| `turn.invalid_output` with `why=plumbing` and a `detail` | A scene held words that belong to the game's own workings (the `detail` is the words). The first try at a scene is sent back for that and another model is asked; the second has the sentence cut out and is shown. The player sees nothing of it |
| `turn.invalid_output` with `why=leak` | A scene gave away one of the story's hidden notes, word for word. Handled the same way: sent back once, then shown without the sentence |
| `turn.invalid_output` with `why=echo` | A scene told the roll's result the wrong way round (a success as a failure). It is never shown. Trying again asks for it afresh |
| `turn.invalid_output` with `why=too_short`, `schema` or `too_few_choices` | A model wrote too little, or not in the form asked. The second model is asked; if both do it, the player is asked to try again |
| `turn.failed`, with lines of code under it | Something broke that nobody planned for. The lines say where. Send them, with `paracosm report`, to whoever builds the game |

The same turn failing **every** time it is tried is a fault in the game, not in the story
or the player. It happened once, on 15 Dec 2026: the list of words that must never show
held "the engine", so a story with a ship in it lost every scene that spoke of the
engine. Send the log lines to whoever builds the game.

## A player is told play is paused until tomorrow

"Something is not right on my side: this account has used far more today than any plan
allows" is the daily backstop of one account. It is set at twice what every allowance of
the player's plan costs to serve, so ordinary play cannot reach it, however much of it
there is in a day.

```sh
paracosm player show <id>
```

The last line says what the account has cost in the last day, scenes aside, and the
amount at which play pauses. Nothing has to be lifted: the count is of the last 24 hours,
so play comes back by itself as the day's costs pass out of it.

| What you see | Do |
| --- | --- |
| One account far above the others, and nothing in the story to explain it | `paracosm logs -p warning` around that time, and send `paracosm report` to whoever builds the game: something is being made or asked for over and over |
| It was you | It cannot be, from 25 December 2026: your own account is never paused by it. Before that it was, by one story and one scene in a day. `paracosm update` |

## The game is spending too much

```sh
paracosm budget
```

Every budget line has a limit, and the game stops spending on a line that reaches it.
Free play and pictures pause by themselves; players in the middle of a story finish it.

| What you see | Do |
| --- | --- |
| Free play has paused itself | Decide: raise the line (`paracosm set budgets.free_play 80`) or leave it paused until the month turns. `/resume` lifts the pause |
| Pictures have paused themselves | `paracosm media` shows what was made and what it cost. `paracosm media on` after you have looked |
| One account is costing far more than the others | `paracosm player show <id>`. `paracosm player restrict <id>` pauses it while you look; `unrestrict` lifts it |
| You want everything to stop spending now | `/pause` (no new free stories), `paracosm media off`, and if need be `/maintenance on` |

## Scenes have closed by themselves, or will not start

```sh
paracosm walks
```

| What you see | Do |
| --- | --- |
| A message that the video vendor counted more scene time than the game did, and "Scenes: closed" | Once for each day the game sets the vendor's count of scenes and seconds beside its own. The vendor's ran clearly past it, so the game closed scenes and told you the day and both counts. If something else used the same vendor account that day (a scene started by hand, another program with the same key), nothing needs fixing: `paracosm walks on` opens scenes again, and that day is not checked a second time. If nothing else did, the key may be in other hands: make a new one at the vendor and give it to the game with `paracosm walks on --again`. An account the game shares with anything else will trip this on every day it is so used |
| A message that the video vendor "has retired the model" a scene runs on, or "says it will" | The vendor stops serving a model on a date it gives ahead. The game reads its list of models a few times a day, and its notice on each scene it starts. When the model is gone, a scene of that kind cannot be started, and the game has stopped offering it; scenes of the other kind go on. Do what the message says. For the scene a player walks in: `paracosm walks try act` shows you the other kind, and `paracosm set scenes.at decision` gives it to stories. `paracosm walks` says how things stand at any time |
| A message that the video vendor's account "has no credit left", and "Scenes: closed" | The vendor ended a scene while it played, because the game's account there has run dry. The game closed scenes, gave back the scene that was cut short, and makes clips the short way meanwhile. Add credit at the vendor, then `paracosm walks on`. If the account is still dry, the next scene to be started says so again |
| A message that the video vendor refused to start a scene or a longer clip, "answering that payment is required", and "Scenes: closed" | The vendor gives that answer for three things and does not say which. The account has no credit left: add credit. Or the key the game holds has reached a spending limit of its own, which adding credit does not lift: make a new key at the vendor and give it to the game with `paracosm walks on --again`. Or billing is not set up there. Then `paracosm walks on`. If it is still refused, the next scene to be started says so again |
| Players say "The scene did not start. Nothing was taken for it" | `paracosm walks` lists the last scenes and says how far each got. "The model began, and no picture reached the page" is nearly always their connection: a scene's picture needs a kind of connection some office and school networks refuse, and another network often carries it. Anything else, for everyone, is on this side: run `paracosm walks try`, which first runs the game's own half of a scene and says which step fails. Nothing is taken from a player either way. Each try costs you 14 to 49 cents, and after three in a day a player gets no more until tomorrow |
| "Scenes are resting for today" | Scenes cost more than the day's limit (`paracosm walks` says what). They open again tomorrow by themselves |
| You want them shut now | `paracosm walks off`. A scene that is playing plays out and is ended at its time |

## Money looks wrong

The game checks its own books against Telegram's list of Star transactions every day and
at every start. To check now:

```sh
paracosm reconcile
paracosm payments --days 7
```

| What you see | Do |
| --- | --- |
| A player paid and did not get their plan | `paracosm reconcile` finds payments the game missed and gives what they paid for. If it is still missing: `paracosm grant give <id> <plan> --days 30 --source comp`, and put the charge id in a note for whoever builds the game |
| A player was charged twice | The game refunds a charge for something already held by itself. `paracosm payments <id>` shows it |
| A player asks for a refund | Your decision, always. `paracosm refund <charge id> --yes --reason "..."`. The plan it paid for ends at once; their stories are kept |
| Purchases are being refused | `paracosm switch` and look at `sales_stopped`. The game trips it when it is unwell. `paracosm switch sales_stopped off` when it is well again |
| You need to stop selling now | `paracosm switch sales_stopped on`. Plans already bought are untouched, and renewals still go through |

Payment questions from players arrive at the desk marked with a two-day deadline.

## Something a player should not have seen

| What happened | Do |
| --- | --- |
| A player reports a scene | It is on the desk with the scene attached, if they allowed it. Answer them there. If the scene crossed a line the game should hold, put its words in a note for whoever builds the game |
| A player is pushing the game toward a hard line | The game restricts the account by itself after repeated attempts and tells you. `paracosm player show <id>`, then `unrestrict` if it was a mistake or `paracosm player block <id> --yes` if it was not |
| Someone says they are under 18, or their phone does | The game stops play for that account by itself and tells you. Two weeks later it deletes the account and its stories. If they write to say it was a mistake before then: `paracosm player unrestrict <id>`, and nothing is deleted |
| A message sounds like someone in crisis | The game steps out of the story once and points to people who can help. It tells you, without their words. There is nothing for you to do in the game |
| A rights holder writes | `TAKEDOWN.md` |

## A player wants their data, or wants it gone

| They ask | Do |
| --- | --- |
| To delete everything | They can: `/deletemydata`. If they ask you instead: `paracosm player forget <id> --yes` |
| For a copy | `/saves`, a story, "Take a copy" gives them each story as a file. `/me` shows what the game holds about them |
| To delete one group table's story | `paracosm table drop <id> --yes`. Only the table's host can ask |

## Data was lost, or the server died

```sh
paracosm backup list
```

Backups are made every night. Restoring is in `deploy/README.md` under "Restoring for
real": stop, `paracosm restore <file>`, start. The game finishes any turn the backup
caught half-way. What was played after that backup is gone, so tell the players who
were playing, in your own words, with `/note`.

A backup holds every story's words, its plan and its rolls, and none of its pictures:
thirty nights of every picture ever kept would be most of a disk. After a restore a story
reads as it did, a chronicle's chapters are there as words, and the pictures made since
the server died are gone. If the old disk can still be read, copy `tables/*/kept` across
before you start the game, and they are back.

Before you ever need it, prove it works: `paracosm backup drill`.

## A new version made things worse

```sh
paracosm update         # fetches the newest version again
```

There is no one-command way back to an older version yet. If an update breaks the game,
`paracosm report` and the last lines of `paracosm logs` are what whoever builds the game
needs. If it is a story of your own that went wrong (scenes that stopped making sense,
pictures of the wrong people), `paracosm story pack` is: the story itself, in one file. `/maintenance on` tells players the table is closed for a moment, in the game's
own voice, while it is put right.

## You are going away

`/away 7` in your chat with the bot. Players who write are told when you are back, the
Daily runs earlier chapters again, and the game keeps its own limits. `/back` ends it
early.
