# Running Paracosm on a server

One command puts the game on a server and starts it. This page says what that command
does, what is in this folder, and what is left to do by hand before strangers play.

## Setting it up

```sh
curl -fsSL https://raw.githubusercontent.com/thesubtleforces/paracosm/claude/practical-euler-fhbdi8/start.sh | bash
```

Before you paste it, get a token for a **new** bot from @BotFather (`/newbot`): Telegram
gives a token only to a person, and only one program may run a bot, so the bot your
friends use today is left alone. Have your OpenRouter key to hand too.

### Looking first

```sh
curl -fsSL https://raw.githubusercontent.com/thesubtleforces/paracosm/claude/practical-euler-fhbdi8/private-test.sh | bash
```

`private-test.sh` is the same setup with a look in front of it. Run like this it changes
nothing: it writes no file, installs nothing, starts and stops nothing, and asks for no
password and no key. It fetches the first few kilobytes of the game's download, to read
which version is the newest, and asks Telegram and OpenRouter for one answer each, to see
that the machine can reach them.

It prints one line for every step below, marked `ok`, `to do`, `STOP` (something only you
can put right, such as a machine that cannot reach Telegram) or `?` (kept where only the
game's own user can read, and so not visible to you). With ` -s -- --apply` on the end of
the line it does the steps marked `to do` by handing over to `start.sh`, then looks again.
When nothing is marked `to do`, `--apply` changes nothing: it does not fetch the code
again and does not restart the game.

Which version is on the machine is written in `/opt/paracosm/VERSION` when the code is
fetched, and is the first thing `paracosm report` says after the engine's own number. A
new version being pushed is what turns "The game's files" back to `to do`.

Where there is no Python, both scripts offer to install it with the system's own package
manager: `pacman` on Arch and Omarchy, `apt-get` on Debian, Ubuntu and Raspberry Pi OS,
`dnf` on Fedora.

In order, the command:

1. Finds Python 3.11 or newer, and offers to install it if there is none. The engine
   needs nothing else.
2. Puts the code in `/opt/paracosm` and makes a user of its own for the service,
   `paracosm`. Stories go in `/srv/paracosm`, backups in `/srv/paracosm-backups`, settings
   in `/etc/paracosm/paracosm.toml` and keys in `/etc/paracosm/env`. An update replaces the
   code and touches none of the rest.
3. Asks for the bot token and the OpenRouter key, hidden as you paste, and checks each
   against its own service. A token another program is already running is refused, with
   the reason. The keys are saved in a file only the service's user can read, and appear
   in no message and no log.
4. Waits for you to press Start on the bot, and writes the settings with you as the owner
   and the doors closed to everyone else.
5. Writes the eight starter stories' hidden plans (about $1.30 on your key, once).
6. Runs the doctor and sets the bot's command menu.
7. Installs and starts the service, which answers the Start you pressed. It restarts if
   it stops or hangs, comes back after a reboot, and is backed up every night.

Run again, it asks nothing: it stops the game, replaces the code, checks everything and
starts it again. Without administrator rights or without systemd, it puts everything in
`~/paracosm` instead and runs in the terminal until you close it.

It needs `sudo` once, to install the service. It never touches another bot, never opens
the doors, and does not encrypt the disk (see "Before strangers play").

## The short command

Setup leaves a command called `paracosm` that already knows this machine's settings and
keys. It runs the engine's own commands as the service's user, so nothing needs a flag, a
path or a key typed by hand.

| To do this | Run |
| --- | --- |
| See whether it is running | `paracosm status` |
| Read what it has been doing | `paracosm logs` (add `-f` to follow). A turn that failed is there with its reason; `-p warning` shows only what went wrong |
| Stop it, start it | `paracosm stop`, `paracosm start`, `paracosm restart` |
| Fetch the newest version | `paracosm update`. It ends by saying what is new since the version this machine had |
| See what changed in the game | `paracosm changes` (the newest twelve), `paracosm changes --all` |
| Check everything that should be true | `paracosm doctor --live` |
| See what has been spent, and the limits | `paracosm budget` |
| A report that is safe to paste to whoever builds the game | `paracosm report` |
| How many played, finished, came back and paid (`docs/launch/METRICS.md`) | `paracosm stats` |
| A start link with a label, to see which post brings players | `paracosm link <label>` |
| Write, read and approve a chapter of the Daily (`docs/launch/COMMUNITY.md`) | `paracosm daily` |
| Switch on pictures, clips and voice (asks for a fal.ai key, once) | `paracosm media on` |
| Pause them, or see what was made and spent | `paracosm media off`, `paracosm media` |
| Set up plans bought in the iPhone app (asks for the purchase provider's two keys; sells nothing by itself) | `paracosm purchases on` |
| Where that stands, and whether the provider's notices arrive; stop selling in the app | `paracosm purchases`, `paracosm purchases off` |
| The launch, step by step, and what stands in the way of the next step | `paracosm gates` |
| Change one setting (the game restarts with it, or keeps the old one if it cannot) | `paracosm set <name> <value>`; `paracosm set` lists them |
| Let anyone play, or take that back | `paracosm doors open`, `paracosm doors closed` |
| Put the game's site at an address of your own, through one tunnel | `paracosm site play.example.com` |
| Move the game to the bot your players already know | `paracosm takeover` |
| Every other command | `paracosm help` |

The launch itself, in order, is `docs/launch/RUNBOOK.md`.

## What is in this folder

| File | What it is |
| --- | --- |
| `paracosm.service` | The bot as a systemd service: one process, restarted if it dies or hangs |
| `paracosm-backup.service`, `.timer` | The nightly backup |
| `paracosm-nightly.service`, `.timer` | A nightly check of the game on real models. Not enabled by setup: it spends a little each night |
| `paracosm-tunnel.service` | The tunnel that carries the site's address to the game. Put in place by `paracosm site`, not by setup |
| `paracosm.sh` | The short command, before setup fills in this machine's paths |
| `monitor.py` | The watchdog. It runs on a **second** machine |

Setup copies the service files into place. Nothing here is installed by hand, and neither
the keys nor the settings are ever committed.

Beside this folder, setup also installs `site/`: the app's web build as plain files, made
ahead of time (`app/scripts/site.sh`). The game serves those pages itself, from the same
address as the app's API, so a server never needs Node and the outside needs one way in.

## In a container

For those who would rather run the game in a container than as a service. It is the same
engine, with nothing set up for you: you bring the settings file and the keys. The one
command above remains the supported way.

**This image has not been built or run where it was written** (there was no container
daemon there). Its layout and environment were tried outside a container. Treat your
first build as a test, and say what happened.

```sh
docker build -t paracosm .
mkdir paracosm-config
cp engine/config/paracosm.example.toml paracosm-config/paracosm.toml
# In that file, under [access], set owner_telegram_id to your own Telegram id.
printf 'PARACOSM_BOT_TOKEN=%s\nOPENROUTER_API_KEY=%s\n' '<the bot token>' '<the key>' > paracosm.env
chmod 600 paracosm.env

game="--env-file paracosm.env -v $PWD/paracosm-config:/config:ro -v paracosm-data:/data paracosm"
docker run --rm $game worlds build      # the eight starter stories' plans: about $1.30, once
docker run -d --name paracosm --restart unless-stopped $game
docker logs -f paracosm
```

The game talks to Telegram by asking, so the container needs no port published. Stories
are in the `paracosm-data` volume; back that up, and everything under "Before strangers
play" applies to it as it does to a server. Any of the game's own commands runs the same
way: `docker run --rm $game budget`. The site and the app's API are not covered here:
they need the tunnel, which `paracosm site` sets up on a server.

## Before strangers play

For you and friends you invite, the command above is all of it. Before the doors open to
people you do not know:

1. **Put the data folder on an encrypted volume.** Telegram requires player data to be
   encrypted at rest. `/srv/paracosm` is where the service keeps it, and `paracosm doctor`
   says whether it can see that it is encrypted.
2. **Check the bot's own settings.** Two matter a great deal: **group privacy must be
   on**, and **topics in private chats must be off** (they add a 15% fee to every Stars
   purchase). `paracosm doctor --live` reads both, and `paracosm doctor --live --fix` sets
   them itself, as setup and every update do: there is nothing to do in BotFather. If
   privacy had to be turned on, remove the bot from each group and add it again, or the
   old setting stays in force there.
3. **Send the backups somewhere else, encrypted** (next section), and watch the game from a
   second machine (the section after).

The service runs the doctor before every start, and does not start while it fails.

## Backups

A backup holds the main database, every table's own database and the starter worlds'
hidden plans. It is taken while the bot runs.

1. On a machine that is **not** the server, make a key pair: `age-keygen -o paracosm-backup.key`.
   Keep that file there. Put its public key (the line starting `age1`) in the server's
   config as `[backup] age_recipient`. The server can now write backups that it cannot read.
2. Set `[backup] dir` (for example `/srv/paracosm-backups`) and, to copy each backup off the
   server, `[backup] ship`, for example
   `["rsync", "-a", "{file}", "backup@otherbox:/srv/paracosm-backups/"]`.

Setup has already turned the nightly timer on. Until step 1 is done its backups are plain
files in `/srv/paracosm-backups` on the same disk: enough to undo a mistake, not enough to
survive the disk.

Each night the backup is made, read back to prove it is whole, encrypted, shipped, and
backups older than 30 days are deleted (the newest three are always kept).

**Prove it restores.** `paracosm backup drill` makes a backup, unpacks it somewhere else and
compares it with the live game. Run it before pilot players arrive, and again after any
change to how data is stored.

**Restoring for real.** On the machine that holds the key:

```sh
age -d -i paracosm-backup.key paracosm-20270101T092000Z.tar.gz.age > paracosm-20270101T092000Z.tar.gz
```

Copy the result to the server, stop the bot, then:

```sh
paracosm stop
paracosm restore paracosm-20270101T092000Z.tar.gz
paracosm start
```

A data folder that already holds a game is not overwritten unless you add `--force`, and
then it is moved aside, not deleted. Start the bot: it finishes any turn the backup caught
half-way, once, with the dice it had already rolled. Delete the decrypted copy.

## The watchdog on a second machine

The bot writes `health.json` in its data folder every minute. A machine that is not the
server reads it and tells you when something is wrong, through a channel that is not the
bot (a bot that is down cannot say so):

```
*/3 * * * *  /opt/paracosm/deploy/monitor.py \
    --fetch "ssh game-server cat /srv/paracosm/health.json" \
    --alert "mail -s 'Paracosm needs you' you@example.org" \
    --state /var/tmp/paracosm-monitor.state
```

It raises the alarm once when trouble starts, repeats hourly while it lasts, and says when
it is over. Silence counts as trouble: a report that is five minutes old means the game has
stopped. Test it once by stopping the bot and waiting for the message.

On the server itself, systemd restarts the bot if it exits or if it stops answering
(`WatchdogSec`). The bot pings systemd only while the loop that talks to players is alive.

## Day to day

| To do this | Run |
| --- | --- |
| See that all is well | `/status` in your own chat with the bot, or `paracosm health` |
| Pause new free stories, or lift the pause | `/pause`, `/resume` |
| Close the table for a while | `/maintenance on`, `/maintenance off` |
| Read and answer players | `/desk`, then reply to a card; or `paracosm desk` |
| The board, the news and notes to players | `docs/launch/COMMUNITY.md` |
| Pause one account, or lift it | `paracosm player restrict <id>`, `unrestrict` |
| Close an account for good, or delete its data | `paracosm player block <id> --yes`, `forget <id> --yes` |
| Delete everything one group table has played | `paracosm table drop <id> --yes` |
| Stop a property being used, at its owner's request | `paracosm takedown add "<name>" --alias "<other name>"` |
| See what was spent | `paracosm budget` |
| See what came in, and who is paying | `paracosm plans`, `paracosm payments` |
| Give a payment back | `paracosm refund <charge id> --yes --reason "..."` (the plan it paid for ends) |
| Give someone a plan | `paracosm grant give <id> worldbuilder --days 30 --source gift` |
| Play as a Visitor or as any plan yourself, to see what its holder sees | `/playas` in your own chat with the bot, then tap one; or `paracosm playas resident`. `paracosm playas off` goes back |
| A month's charges and refunds for the books | `paracosm statement <file.csv> --month 2027-01` |

Anything that deletes is command-line only, asks for `--yes`, and is carried out by the
running bot behind whatever that table is doing.

## Taking payments

Offers and payments are two switches, and both ship off. `docs/design/PRICING.md` says what
is sold and what the game does with each thing Telegram can tell it. Before turning them on:

1. Name the seller (`[legal] seller`) and link the full terms (`[links] terms`).
2. Buy and refund each product once on the test bot, for 1 Star each: the payment test,
   below.
3. Run `paracosm econ --measured` on the pilot's real costs. It says whether a typical month
   keeps enough, and `doctor` fails payments that are on without it.
4. Enrol the pilot players as Founders: `paracosm founder pilots --yes`.
5. `paracosm doctor --live`, then `paracosm switch payments_enabled on`. Turn
   `offers_enabled` on when plans should also be shown at an ending and at a weekly limit.

### The payment test

Everything about Stars here was written from Telegram's documentation and tried against a
stand-in. The payment test is how it is tried against Telegram itself, with a few of your
own Stars, most of which come back:

```sh
paracosm paytest on        # or add  -s -- --test-payments  to the line that set the game up
```

Every price becomes 1 Star and nobody but you can buy. In Telegram, send `/paytest` to the
bot and follow its five steps: buy a plan, try to pay the same checkout twice, have it
refunded, buy a plan that the bot stops and you then stop, buy a one-off, and leave one
1-Star plan running so that its renewal in 30 days is seen. Each step says what Telegram
did. `paracosm report` then prints the findings and the shape of every payment message
Telegram sent, with no ids in it, to paste back to whoever is building the game.
`paracosm paytest off` puts the real prices back.

It does not run on a game whose `env` is `"production"`, it makes nobody a Founder, and
the shop's own switches stay off throughout.

After the switches are on, the bot looks after itself: it answers checkouts, reminds buyers three days
before a renewal, ends plans that were not renewed, refunds a charge for something already
held, checks its books against Telegram's every day, and stops selling while it is unwell.
Payment questions land on the desk with a two-day deadline. Everything else about money is
yours: a refund is always a command you run.

## How many players at once

`workers` in the config is how many players can be mid-turn at the same moment: each
worker holds one model call while it waits for the answer. The drill measured it with 200
chats all moving in the same instant:

| workers | Half of all moves answered within | 95% within |
| --- | --- | --- |
| 8 | 30 seconds | 73 seconds |
| 48 | 2.9 seconds | 6.5 seconds |

The default is 32. Workers are threads waiting on the network, so more of them cost
little; the limit that matters first is how many calls at once the model vendor allows.

## Letting people in

While the doors are closed (`access.mode = "allowlist"`), four ways:

| Whom | How |
| --- | --- |
| One person, or a few | `/invite` in your own chat with the bot gives a link for one person; `/invite 5 the Tuesday group` gives one for five. Whoever opens it is in. `paracosm invite` lists them; `invite revoke <code>` stops one |
| Up to ten people, picked by you | Open `https://t.me/botinvite/<your bot>` in your own Telegram and pick them: no link to send and no code. Telegram tells the game, which lets each one in and welcomes them. Only the maker's own picks count |
| A whole group chat | Add the bot to the group and send `/allowhere` there yourself. The group is then told how a table plays |
| Someone who has already tried | `paracosm allow pending` shows who was turned away; `paracosm allow add <id>` lets one in |

## The load drill

```sh
python -m paracosm drill --chats 20 --turns 30 --faults
```

plays many chats at once through the real engine and a fake Telegram, with timeouts, model
outages and crashes in the middle of turns, and checks every reply: nothing shown in the
wrong chat, nothing lost, doubled or blank. It uses a data folder of its own. Run it after
any change to the engine. `--break delivery` breaks isolation on purpose, to show that the
drill would notice.

```sh
python -m paracosm drill --chats 200 --turns 30 --apps 50 --faults
```

adds installs of the app, playing through the API over HTTP beside the chats. Their turns
die half-way too, and the phone asks again with the same id. Plans are bought and refunded
at a stand-in for the purchase provider, whose notices come once, twice, late, never, or
forged. A second phone finds its account through Sign in with Apple and sits down at the
first phone's table. Every phone's feed is then checked against its table and against
every chat, and the game's books against the store's. `--break feed` answers one phone from
another phone's table, and the drill has to notice.
