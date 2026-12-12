# Running Paracosm on a server

What is in this folder, and the few things to do by hand. The full launch runbook comes
later; this is enough to run the bot for pilot players and to know it is being watched.

| File | What it is |
| --- | --- |
| `paracosm.service` | The bot as a systemd service: one process, restarted if it dies or hangs |
| `paracosm-backup.service`, `.timer` | The nightly backup |
| `monitor.py` | The watchdog. It runs on a **second** machine |

Secrets go in `/etc/paracosm/env` (a copy of `engine/config/.env.example`), readable only by
the service's user. Settings go in `/etc/paracosm/paracosm.toml` (a copy of
`engine/config/paracosm.example.toml`). Neither is ever committed.

## Before the first start

1. **Put the data folder on an encrypted volume.** Telegram requires player data to be
   encrypted at rest. `/srv/paracosm` is where the unit expects it.
2. **Run the doctor.** It says what is missing, one line each:

   ```sh
   sudo -u paracosm env $(sudo cat /etc/paracosm/env | xargs) \
       /opt/paracosm/venv/bin/python -m paracosm --config /etc/paracosm/paracosm.toml doctor --live
   ```

   `--live` reads the bot's own settings from Telegram. Two of them can only be set in
   BotFather and matter a great deal: **group privacy must be on**, and **topics in private
   chats must be off** (they add a 15% fee to every Stars purchase). After turning privacy
   on, remove the bot from each group and add it again, or the old setting stays in force
   there. `doctor --live --fix-commands` sets the command menu.
3. **Only one process may poll a bot token.** If another program was running this bot, stop
   it and issue a new token in BotFather before starting this one.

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
3. `sudo systemctl enable --now paracosm-backup.timer`.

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
python -m paracosm --config /etc/paracosm/paracosm.toml restore paracosm-20270101T092000Z.tar.gz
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
| Pause one account, or lift it | `paracosm player restrict <id>`, `unrestrict` |
| Close an account for good, or delete its data | `paracosm player block <id> --yes`, `forget <id> --yes` |
| Delete everything one group table has played | `paracosm table drop <id> --yes` |
| Stop a property being used, at its owner's request | `paracosm takedown add "<name>" --alias "<other name>"` |
| See what was spent | `paracosm budget` |
| See what came in, and who is paying | `paracosm plans`, `paracosm payments` |
| Give a payment back | `paracosm refund <charge id> --yes --reason "..."` (the plan it paid for ends) |
| Give someone a plan | `paracosm grant give <id> worldbuilder --days 30 --source gift` |
| A month's charges and refunds for the books | `paracosm statement <file.csv> --month 2027-01` |

Anything that deletes is command-line only, asks for `--yes`, and is carried out by the
running bot behind whatever that table is doing.

## Taking payments

Offers and payments are two switches, and both ship off. `docs/design/PRICING.md` says what
is sold and what the game does with each thing Telegram can tell it. Before turning them on:

1. Name the seller (`[legal] seller`) and link the full terms (`[links] terms`).
2. Buy and refund each product once on the staging bot, with a staging price list at 1 Star
   (`[billing] tiers = "/etc/paracosm/tiers-staging.toml"`).
3. Run `paracosm econ --measured` on the pilot's real costs. It says whether a typical month
   keeps enough, and `doctor` fails payments that are on without it.
4. Enrol the pilot players as Founders: `paracosm founder pilots --yes`.
5. `paracosm doctor --live`, then `paracosm switch payments_enabled on`. Turn
   `offers_enabled` on when plans should also be shown at an ending and at a weekly limit.

After that the bot looks after itself: it answers checkouts, reminds buyers three days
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

While the doors are closed (`access.mode = "allowlist"`), three ways:

| Whom | How |
| --- | --- |
| One person, or a few | `/invite` in your own chat with the bot gives a link for one person; `/invite 5 the Tuesday group` gives one for five. Whoever opens it is in. `paracosm invite` lists them; `invite revoke <code>` stops one |
| A whole group chat | Add the bot to the group and send `/allowhere` there yourself |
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
