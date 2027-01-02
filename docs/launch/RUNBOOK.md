# The launch runbook

How to take Paracosm from "it runs for me" to strangers paying for it, one step at a
time. Every step is a command. You never edit a file.

On the server, `paracosm` is the short command the installer left. If you have not run
the installer yet, that is step zero:

```sh
curl -fsSL https://raw.githubusercontent.com/thesubtleforces/paracosm/claude/practical-euler-fhbdi8/start.sh | bash
```

To see every step of it first, with nothing changed, run the look instead. It says what
is done, what is not, and which version is on the machine beside the newest one. Add
` -s -- --apply` to the end of the line to do what is left:

```sh
curl -fsSL https://raw.githubusercontent.com/thesubtleforces/paracosm/claude/practical-euler-fhbdi8/private-test.sh | bash
```

## The map

```sh
paracosm gates
```

It lists the nine steps of the launch and how many of each step's gates hold, and marks
where you are. A gate is something that has to be true before a switch is turned.

```sh
paracosm gates pilot        # one step in full
```

| Mark | Means |
| --- | --- |
| ✓ | It holds |
| ✗ | It does not. The line under it is the command that makes it true |
| ? | Only you can know. Answer with `paracosm gates say <gate> yes` (or `no`), and a few words on why if you like |
| … | A number that rests on too few players to mean anything yet |

When every gate of a step holds, the last line is the switch to turn. Nothing turns by
itself.

The numbers behind the gates are proposals. To change one:
`paracosm set gates.ending_rate 0.5` (the names are listed by `paracosm set`).

## The steps

### 1. The pilot: you, and the people you invite

The doors are closed. Only you, and whoever you invite, can play. Everyone invited plays
with the full pilot plan, so you see the real costs.

| To | Run |
| --- | --- |
| See what is missing | `paracosm gates pilot` |
| Prove a backup can be restored | `paracosm backup drill` |
| Let one person in | `/invite` in your own chat with the bot. It answers with a link for them |
| Have a table's private answers back in front of everyone | At a table, a player's own questions (`/sheet`, `/help`, `/report`, `/terms`, `/privacy`) are asked and answered where only they can see, since 28 December. If a table has trouble with it: `paracosm set telegram.private_answers false`, then `paracosm doctor --live --fix` |
| See a scene as one message under its picture, before any player does | `paracosm try scene` sends a sample to your own chat with the bot three ways and prints what Telegram made of each. If all three say yes: `paracosm set telegram.rich_scenes maker` sets every scene that way in your own chat alone (`all` for every private chat, `off` to go back). If one says no, nothing should be switched on: paste the lines back to Claude |
| Have an ending's clip put into the ending's picture, as one photo that moves | `paracosm set telegram.live_endings maker` does it in your own chat alone; finish a story on a plan that makes clips and look. `all` does it for everyone, `off` goes back to a picture and a clip. Nobody has seen one yet |
| See a roll with a bar under its words, before any player does | `paracosm try roll` sends three sample rolls to your own chat with the bot (one that works, one that is close, one that fails), each with a bar under its words: the die's twenty faces, pale where it fails, dark where it works, solid where it fell. It changes nothing. If you want it: `paracosm set telegram.roll_bar maker` puts it under every roll in your own chat alone, `all` in every private chat, `off` takes it away. A table has none |
| See a roll drawn in a chat, before any player does | The same command then tries the roll as a drawing, and says what Telegram made of it. If you want them: `paracosm set telegram.roll_drawn maker` draws every roll in your own chat alone, `all` in every private chat, `off` goes back to a line of words. Private chats only: Telegram does not take such a message in a group yet. **Tried on 29 December: Telegram refused it.** Since 13 November 2026 it takes such a drawing from no ordinary bot, has given no date for their return, and offers nothing to apply for (its own pages do not say so; the people who keep its Bot API do). The command says so when it meets it. Leave the setting off, and run the command again another week |
| Let up to ten people in at once, with no link to send | Open `https://t.me/botinvite/<your bot>` in your own Telegram (the game prints the address whenever you make an invitation) and pick them. Telegram tells the game who you picked; each is let in and gets the welcome, as if they had pressed Start. It works for the account the game knows as its maker, and for nobody else. Not yet seen on a real bot: Telegram added it in November 2026, and it was built from Telegram's documentation |
| Let a group in | Add the bot to the group, then send `/allowhere` there yourself. The group is then told how a table plays: choosing a story, taking a seat by tapping a hero, and that the game reads only commands, taps and replies to its own messages. Leave the bot's group privacy on in @BotFather: the game is built for it, and `paracosm doctor` fails without it |
| Say you have played a short and a full-length story to the end | `paracosm gates say played_both yes` |
| Play as a Visitor, or as any plan, to see what its holder sees | `/playas` in your own chat with the bot, then tap one. You get that plan exactly, counted from then, for seven days or until `/playas off` |
| See what it is costing | `paracosm budget` |
| Read what players tell you | `/desk` in your chat with the bot |
| Give the people in the stories their faces | Nothing to run. `paracosm update` draws them after it has written the stories' plans, where the game has a picture key (about 25 cents for the eight starter stories; `paracosm media on` gives it the key, and draws them then). They show in the app once a story has met each person. To keep them for plans that keep characters recognisable: `paracosm set faces.people plans`. To have none: `paracosm set faces.people off`. To draw them all again: `paracosm worlds art --people --force` |
| Give each story its map | Nothing to run. `paracosm update` draws them after the faces, one for each story whose plan lists its places, where the game has a picture key (about 6 cents for the eight starter stories; `paracosm media on` draws them when it is given the key). The app's Table tab shows a story's map dark, and lights each place as the story reaches it. To have none, and the places as a list: `paracosm set maps.drawn false`. To draw them all again: `paracosm worlds art --maps --force` |

Watch each morning's "Yesterday in Paracosm" message, and `paracosm stats` when you want
the whole picture. To step back: `paracosm invite revoke <code>` stops a link, and
`paracosm allow remove <id>` takes one person off the list.

### 2. The cold test: ten strangers, one at a time, nobody helping

The question this step answers is the one that matters most: would someone who does not
know you rather play this than talk to a plain chatbot?

| To | Run |
| --- | --- |
| Make one link for each tester | `paracosm invite new --note "cold tester 1"` |
| See how they did | `paracosm stats --days 28` |
| Record what the pilot players told you | `paracosm gates say pilots_goal yes "two of three named the lamp"` |

Ask each tester two things afterwards, and write the answers down with `gates say`: what
were you trying to do, after your third turn? And would you go on with this, or with a
chatbot given the same idea?

### 3. The quiet opening: anyone on Telegram can play, free

```sh
paracosm gates opening
```

| Gate | The command |
| --- | --- |
| What the pilot players keep. Opening ends the plan they played on, so decide first | `paracosm founder pilots --yes --days 30` numbers them as Founders and gives each a month of it. Then `paracosm gates say pilots_settled yes` |
| The terms are approved | Read `docs/legal/`. Then `paracosm set legal.terms_version 2027-01` (any word that does not begin with "draft") |
| An address players and rights holders can write to | `paracosm set legal.contact <an address that is not your own>` |
| Who makes the game | `paracosm set maker.name "<how you sign>"`, and `paracosm set maker.about "<a few sentences, in the first person>"` |
| The stories are on an encrypted disk | See "Two jobs done by hand", below |
| Backups leave the machine, encrypted | See the same section |

Then:

```sh
paracosm doors open
```

It checks the gates once more and refuses while any is open (`--anyway` overrides it).
If the game's own checker will not start with the doors open, they are closed again and
the game is left running as it was. New players beyond the day's number wait in a line
and are told their place: `paracosm set limits.new_players_per_day 50` changes the number.

To step back: `paracosm doors closed`. Everyone who was already playing stays in.

The Daily gives people who come back something new each day, and something to send a
friend. Its first week is written on your server from seven premises that ship with the
game (about 40 cents, on your key):

```sh
paracosm daily week                 # writes seven chapters, and shows each
paracosm daily approve <number>     # for each one you have read and like
paracosm daily on
```

A chapter you do not like: `paracosm daily retire <number>`, then `paracosm daily week`
again writes that one afresh, in its own place. Nothing reaches a player unapproved.

Before the opening, set the bot up. Two of its settings at Telegram matter a great deal.
`paracosm doctor --live` reads both, and `paracosm doctor --live --fix` puts them right
by itself (a bot can set them for itself since Telegram's Bot API 10.5; setup and every
update do the same). Nobody has to visit @BotFather for them:

- **Group privacy: on.** If it had to be turned on, remove the bot from each group it is
  in and add it again: Telegram applies the change to a group only then.
- **Topics in private chats: off.** They add a 15% fee to every Stars purchase.

Its face is set from here, by one command:

```sh
paracosm look
```

It shows you the bot's picture (the mark, which the game carries as a file), what a
stranger reads before pressing Start, and the line on the bot's profile, beside what the
bot says today. Then it asks once, and sets all three only if you say yes. Run it again
whenever the words change. The privacy policy link is still set in @BotFather (the
site's `/privacy` page once there is a site; until then leave it empty: `/privacy` in the
chat sends the notice).

- The words it sets. What a stranger sees before pressing Start:

  ```text
  The ferryman said three coins. You have two.

  I'm the Game Master: an AI, which you should know. I tell the story and you are its hero: you say what you do, the dice have their say, and we both find out what happens. Every story on my shelf has more than one ending. For adults. Press Start.
  ```

  The line on the bot's profile:

  ```text
  Many endings. Find yours. A story game told by an AI Game Master. For adults.
  ```

  Both are the game's own words (`about.bot_description` and `about.bot_short` in
  `engine/strings/en.toml`), and a first public word like any other: yours to approve,
  which is what saying yes to the command is. A Telegram that will not take the picture
  still gets the words, and the command says how to set the picture by hand.

### 4. First payments

```sh
paracosm gates payments
```

| Gate | The command |
| --- | --- |
| The seller is named | `paracosm set legal.seller "<the legal name>"`, and `legal.address`, `legal.law` |
| The plans keep enough on real costs | `paracosm econ --measured`. It needs a few hundred turns of real play to mean anything |
| Every kind of purchase and refund was tried for real | `paracosm paytest on`, then `/paytest` in your chat with the bot: five steps, a few Stars. `paracosm paytest off` afterwards |
| The refund rule | Read `docs/legal/refunds.md`, then `paracosm gates say refund_rule yes` |

Then, in this order:

```sh
paracosm switch payments_enabled on     # a plan can be bought by someone who asks (/plans)
paracosm switch offers_enabled on       # plans are also shown at an ending and at a limit
```

Founders are offered a plan first because they are the ones playing. To step back:
`paracosm switch sales_stopped on` refuses new purchases at once and leaves every plan
already bought alone. The game trips that switch by itself if it is unwell.

What is on sale is Resident and Worldbuilder. Everything else is opened by you, one
command each, when you want it:

| To sell | Run | When |
| --- | --- | --- |
| The illustrated chronicle, one at a time (100 Stars) | `paracosm set sell.chronicle true` | With first payments. It needs pictures: `paracosm media on` |
| The Architect plan (1,500 Stars) | `paracosm set sell.architect true` | A month later, once clips and step-inside have proved themselves |
| A day pass (150 Stars) | `paracosm set sell.daypass true` | With Architect |
| One step-inside scene (250 Stars) | `paracosm set sell.walk true` | With Architect |

`false` takes it off sale again. Prices and allowances are the price list's
(`engine/config/tiers.toml`), and an update keeps your choices.

Money afterwards: `paracosm plans` (who is paying), `paracosm payments`, and
`paracosm statement <file.csv> --month 2027-01` for the books. A refund is always a
command you run: `paracosm refund <charge id> --yes --reason "..."`.

### 5. The iPhone beta

Everything you do for the iPhone, in order, is in [`IPHONE.md`](IPHONE.md), with the
words to paste into Apple's forms beside it in [`iphone/`](iphone/). This step and the
next are that guide's gates.

```sh
paracosm gates beta
```

| Gate | The command, or where it is done |
| --- | --- |
| The Apple Developer account exists, in the seller's name | Apple's site, then `paracosm gates say apple_account yes` |
| The app's way in is set up | `paracosm site play.example.com` |
| The drill passed here in the last 30 days, with phones in it | `paracosm drill --chats 200 --apps 50 --faults` (ten minutes, stand-in models, its own data folder) |
| The purchase provider is set up and has been heard from | `paracosm purchases on`, then a test event from the provider's page. `paracosm purchases` says whether it arrived |
| A plan bought in Apple's test store showed, renewed and ended | The checklist's section 7, then `paracosm gates say sandbox_purchase yes` |
| Every line of the checklist passed on your own iPhone | [`iphone/CHECKLIST.md`](iphone/CHECKLIST.md), then `paracosm gates say device_list yes` |

The app is built and sent to TestFlight by one pasted line (`app/ios.sh`; the line is in
`IPHONE.md`). Testers get in by invitation: `paracosm invite new --note "<who>"`, and the
code is pasted into the app's first screen. Two switches are turned at this step:

```sh
paracosm switch apple_payments on       # plans can be bought in the app
paracosm switch app_notifications on    # phones that asked are told three things, and no more
```

Purchases in a test build are Apple's test purchases: free, and they give what a real one
would. That is deliberate, because Apple's reviewers buy the same way. Keep test builds
to people you chose.

### 6. The launch

```sh
paracosm gates launch
```

| Gate | The command, or where it is done |
| --- | --- |
| Apple has approved the app | App Store Connect, then `paracosm gates say apple_approved yes` |
| The approved build asks the phone's age where the law has apps ask | `IPHONE.md`, "The age signal", then `paracosm gates say age_signal yes` |
| Apple's test purchases count | They do unless you turned them off: `paracosm set apple.accept_sandbox true` |
| A week of beta without a crash that lost anyone's turn | `paracosm stats --days 7`, then `paracosm gates say beta_week yes` |
| 6 in 10 stories begun reached an ending; fewer than 1 move in 100 failed | Counted by the game |
| The checker finds nothing that stops play | `paracosm doctor --live` |

Then the switch, and the release in App Store Connect:

```sh
paracosm switch app_devices on          # anyone who installs the app may play
paracosm set api.ios_url https://apps.apple.com/app/<the address Apple gives it>
```

From here an install is a stranger with no invitation. What holds the cost of that is
what already holds it in Telegram: the free-play budget, the daily cap on each free
account, and the number of new players one connection may make in a day. The game does
not yet check that an install is one real iPhone (`paracosm doctor` says so), which is
the first job after the launch.

The first real purchase, and its refund, can only be made once Apple has released the
app. They are a check for the first day: `IPHONE.md`, "The first day".

To step back: `paracosm switch app_devices off` closes the app to new installs and leaves
everyone already playing alone. `paracosm purchases off` stops selling in the app.

### 7. The review, 28 days after first payments

```sh
paracosm gates review
```

Five players paying, one chronicle for every ten finished stories, fewer than one
payment in twenty refunded. If they hold, go on. If not, change one thing and run the 28
days again. The two experiment cards in `docs/launch/experiments/` say what is being
tested and what would end it.

### 8. The ultra tier: scenes to step into, and Architect

A month or so after first payments, once the plans that are on sale have held up.

```sh
paracosm gates ultra
```

| Gate | The command, or where it is done |
| --- | --- |
| The game has the video vendor's key, and the site has an address of its own | `paracosm walks on`. It asks for the key, hidden, checks whose it is, and says how many scenes the account may run at once and what a second costs |
| You opened a scene on your own phone, walked around in it, and it ended at its time | `paracosm walks try`. It first runs the game's own half of a scene with nobody watching (about ten cents) and says each step, then sends you the link as a button in your chat with the bot. Tapped there, it opens in the browser inside Telegram, where the page stops before anything is started and offers "Open in Safari" (or Chrome): take that. About $3 of the vendor's balance a scene. Then `paracosm gates say walk_seen yes`. If it does not play, `paracosm walks` says how far it got |
| A scene has played from this machine and is on the books | That tap is it |
| The vendor's count for a day has been set beside the game's, and they agree | `paracosm walks`. It is done once for each day by itself, from the first whole day after the game was given its key |
| On measured costs, with scenes in them, a typical month still keeps half | `paracosm econ --measured` |

Then what is sold:

```sh
paracosm set sell.walk true         # the single scene, 250 Stars
paracosm set sell.architect true    # the plan that includes two a month
```

**Before any of that, in the pilot.** Scenes can be offered while the doors are closed
and nothing is on sale: `paracosm walks on`, then

```sh
paracosm walks pilot 2              # everyone you have let in: two scenes a month each
```

A scene is then offered on the card a story of their own ends on. Each one costs you
about $3 ($2.92 at the video vendor, for a minute of play and the half minute its world
takes to build; the rest to write the place and draw its still), so ten pilot players who
each use both come to about $60 a month. That figure is an estimate until a real scene
has been measured. `paracosm walks pilot 0`
takes it back, and it ends by itself when the doors open. A scene opens on a still, so the
picture service must have its key too (`paracosm media on`). `paracosm walks` says who is
offered one, or what is still missing.

A scene's own rules are in [`docs/design/WALK.md`](../design/WALK.md). Three things to
know as its maker:

- **The second gate is the one that has never been passed.** Where this game was built
  the network refuses the vendor's relay, so a scene has been started, watched, ended and
  booked for real, and its moving picture has never been seen. Your tap is the first.
- **If the vendor's count for a day runs past the game's, scenes close by themselves**
  and you are told the day and both counts. `paracosm walks on` opens them again, and
  that day is not checked a second time. A day that began before the game had its key
  is never judged. Only scenes that the game's own key started and the game did not book
  count towards it. Anything else on the same vendor account (a model you try on the
  vendor's own site, another program with another key) is shown on a line of its own in
  `paracosm walks` and closes nothing.
- **A scene that will not start costs the player nothing and can cost the game as much
  as one that plays.** The vendor bills every second a scene is held, the half minute its
  world takes to build included: a start that comes to nothing is a few cents if the page
  leaves at once, about $3 where the network will not carry the picture, and $4.30 at the
  most. After three in a day a player gets no more until tomorrow, and scenes rest for
  the day at $30 in all. Both limits are part of the build, not settings of yours: say
  if you want them changed. `paracosm walks` lists the last scenes and says how far each
  one got.
- **When the vendor asks to be paid, it is one of three things, and it does not say
  which.** The account has no credit left (add credit). Or the key the game holds has
  reached a spending limit of its own, which adding credit does not lift (make a new
  key at the vendor, then `paracosm walks on --again`). Or billing is not set up there.
  The game closes scenes when it meets that answer and tells you all three, once.
  `paracosm walks on` opens scenes again when it is put right.
- **Scenes run on a different model from the one first built.** On the maker's machine
  the first model's scenes loaded and could not be played. Every model the vendor offers
  was then tried, the maker played each on the vendor's own site, and chose HappyOyster
  Adventure, which builds a small world once and then lets it be walked. The game and
  its page were rebuilt for it. **Nothing of that model has been run for real yet**: the
  first scene opened with `paracosm walks try` is the first.
- **The vendor retired that model on 27 December.** A scene to walk in can no longer be
  started. The game noticed too late to say so beforehand; it now reads the vendor's
  notices, tells you when a model is going and when it is gone, and stops offering a
  scene that cannot open (`paracosm walks` says how things stand). The scene at a
  story's last decision, below, runs on a model of its own and is not affected.

**The scene at a story's last decision (built 25 December; nobody has seen one play).**
The first real scene a player walked in had nothing to do in it, was hard to steer, and
ended before anything happened. So a second kind of scene was built: a story's last
decision, opened as a scene whose buttons are the story's own choices. The scene shows
the hero doing the one that is tapped, and the tap is the player's answer. It runs on
another model of the same vendor (HappyOyster Directing), with the key the game already
has. In order:

```sh
paracosm walks try act              # one test scene, yours alone: about $2.80, $3.85 at most
paracosm set scenes.hold pause      # only if she does not wait for your tap: the model's own pause holds the moment
paracosm set scenes.at decision     # stories offer it, in place of the place to walk in
paracosm set scenes.at ending       # back to the place to walk in
```

Since 29 December a try does four things more, none of which has been seen to play
(`docs/design/WALK.md`, "More of what its model offers"):

| | | To turn it off |
| --- | --- | --- |
| Sound | A scene that has sound shows "Tap for sound" until the page is touched. A tap on an act is such a tap | |
| A cheaper next try | The vendor keeps the place a try builds. The next try opens it and is spared the building: about $1.50 less | `paracosm set scenes.keep_places false` |
| A clip of your act | Your browser records the act as it plays, and the game sends you the clip in your chat with the bot | `paracosm set scenes.keep_clips false` |
| What you can read afterwards | `paracosm walks` says which act was tapped and when, when the scene showed it, whether it had sound, whether the pause held, and what became of the clip | |

| | |
| --- | --- |
| What to look for in the try | Does she wait until you tap? How soon after the tap does she move? Does she do what the button said? Is it her and the same place throughout? `paracosm walks` then says which act was tapped and how many seconds in |
| What a player waits | About a minute while the moment is set (its words and its opening picture), then half a minute while the scene builds. The story's choices stay in the chat throughout, and answering there is still an answer |
| What it costs you | About $2.87 a scene: 7 cents to set the moment (nothing is taken from the player for that), and $2.80 at the vendor. A walked scene is about $3.02 in all. The limits above hold for both kinds. A scene left open while its story is answered in the chat is ended at once, so it is not billed to its end |
| What a player is told | Eleven lines, under `[walk]` in `engine/strings/en.toml`, from `staging` on, and six more from 29 December: the sound button's three labels, the line under a clip of the act, and the page's two lines about the clip. **You read and approved all seventeen on 29 December 2026** (they are listed in `docs/design/WALK.md`, "The words a player reads, approved") |
| What is not built for it | The drill: it still runs scenes of the walked kind only. (`paracosm econ` follows the setting: a scene is counted at $2.87 where stories offer their decision, and at $3.02 otherwise) |

The longer cutscene is a switch of its own, and no gate stands in front of it:

```sh
paracosm switch steered_clips on
```

In a chat, a cutscene is then tried first as the longer kind (about twenty seconds, for
about five cents, made at the same vendor), and the five-second kind is made if anything
at all goes wrong. It needs the vendor's key and nothing else. That Telegram shows the
file as a video is expected and has not been tried: send yourself one ending before you
leave it on.

The vendor is paid from a balance you keep there. When it runs out, the vendor starts
nothing and ends a scene that is playing. The game then closes scenes, gives a scene cut
short back to its player, makes clips the short way, and tells you so in your chat with
the bot. Add credit at the vendor, then `paracosm walks on`.

To step back: `paracosm walks off`, `paracosm switch steered_clips off`.

### 9. Long stories: Epic, and a world without end

Two lengths of story are held back from everyone, whatever their plan: Epic (a saga in
five arcs) and Without end (season after season in one world). Until 23 December they had
been played long on stand-in models only, and forgetting is the first complaint people
make of games like this one. Nobody is offered either until you turn their switch. A saga
someone has already begun goes on, arc after arc, as before.

```sh
paracosm gates long
```

| Gate | The command, or where it is done |
| --- | --- |
| One long story has been played to its last arc on real models, and read for what it forgot | The build played two Epics and three seasons of a world without end on 23 December and read all of it. What they showed, and what was changed between them, is under "A long story on real models" in `docs/design/STORY-STRUCTURE.md`. When you have read it: `paracosm gates say long_read yes` |
| The checker finds nothing that stops play | `paracosm doctor` |

Then:

```sh
paracosm switch long_stories on
```

Plans that have the long kinds (Worldbuilder and Architect, and the pilot's plan) are then
asked "How long a story?" with all five lengths. To step back:
`paracosm switch long_stories off`. Nobody is cut off by it.

## Every switch

`paracosm switch` lists them with their state. All ship off.

| Switch | On means | Turned by |
| --- | --- | --- |
| `maintenance` | Everyone is told the table is closed for a moment; no turn runs | You: `/maintenance on` in the chat, or `paracosm switch maintenance on` |
| `free_play_paused` | Free players cannot begin new stories. A story in progress goes on | You (`/pause`, `/resume`), or the game when a budget line runs out |
| `media_paused` | No new pictures, clips or voice | You (`paracosm media off`), or the game on a spend alarm |
| `payments_enabled` | Purchases can complete | You, at step 4 |
| `offers_enabled` | Plans are shown unasked, at an ending and at a limit | You, at step 4 |
| `sales_stopped` | New purchases are refused; plans already bought are untouched | You, or the game when it is unwell |
| `payment_test` | Every price is 1 Star and only you can buy | `paracosm paytest on` |
| `daily` | The Daily is open | `paracosm daily on`, once chapters are approved |
| `app_devices` | Any install of the app, or a browser on the site, may sign in | You, at the launch |
| `apple_payments` | Plans can be bought in the iPhone app, through Apple | You, at the iPhone beta, once `paracosm purchases on` has set the keys and `paracosm purchases` says a test notice was heard |
| `app_notifications` | Phones that asked are told when you answer a note, when a chronicle is ready, and when a story waits. Never any of a story's words | You, at the iPhone beta |
| `founders_pick`, `world_jam` | Founders choose what comes next; players put forward worlds | You, when about thirty players are active |
| `walks` | A story of a player's own has a scene to step into: its last place, once it has ended, or its last decision where you have set `paracosm set scenes.at decision` | `paracosm walks on`, at step 8. The game turns it off if the video vendor's count for a day runs past its own |
| `steered_clips` | In a chat, a cutscene is tried first as the longer kind, made at the video vendor | You, once the vendor's key is in place |
| `long_stories` | Epic and Without end are offered to the plans that have them. Off, nobody is offered either, and a saga already begun still goes on | You, at step 9 |
| `oneoffs_on_inspired` | One-off purchases are sold on stories built on a named property | Leave off |

## Two jobs done by hand

Everything else in this runbook is one command. These two are not, because neither
could be tried where the game was built, and a script that gets disk encryption wrong
loses your players' stories. Each is half an hour for someone comfortable in a terminal.

### The stories on an encrypted disk

Telegram requires that player data is encrypted at rest.

**If the server is rented** (a VPS), its provider very likely encrypts the disks
already. Check the provider's documentation for "encryption at rest". If it does:

```sh
paracosm set storage.encrypted true
```

**If the server is your own machine** (a Raspberry Pi, a box at home), the data folder
`/srv/paracosm` has to move onto an encrypted volume. On Debian, Ubuntu and Raspberry Pi
OS, with a spare partition or USB drive at `/dev/sdX1` (everything on it is erased):

```sh
paracosm stop
sudo apt-get install -y cryptsetup
sudo cryptsetup luksFormat /dev/sdX1          # asks for a passphrase: keep it somewhere else
sudo cryptsetup open /dev/sdX1 paracosm-data
sudo mkfs.ext4 /dev/mapper/paracosm-data
sudo mkdir -p /mnt/new && sudo mount /dev/mapper/paracosm-data /mnt/new
sudo cp -a /srv/paracosm/. /mnt/new/
sudo umount /mnt/new && sudo mv /srv/paracosm /srv/paracosm.old
sudo mkdir /srv/paracosm && sudo mount /dev/mapper/paracosm-data /srv/paracosm
paracosm set storage.mounted true       # the game now refuses to start without the volume
paracosm doctor && paracosm start
```

The checker then sees the encrypted volume by itself. After a restart of the machine the
volume has to be opened again by hand, and until it is the game will not start. That is
on purpose: it would otherwise begin an empty game in the bare folder underneath.

```sh
sudo cryptsetup open /dev/sdX1 paracosm-data && sudo mount /dev/mapper/paracosm-data /srv/paracosm
paracosm start
```

That is the price of a key that is not kept on the same disk. Delete `/srv/paracosm.old`
once `paracosm backup drill` has passed.

### Backups that leave the machine, and a second pair of eyes

On another machine (not the server):

```sh
age-keygen -o paracosm-backup.key       # keep this file there, and nowhere else
```

Its last line of output starts with `age1`. On the server:

```sh
paracosm set backup.age_recipient age1...
paracosm set backup.ship '["rsync", "-a", "{file}", "you@otherbox:/srv/paracosm-backups/"]'
paracosm backup nightly                 # make one now, encrypted, and send it
```

The same other machine should watch the game, so that you hear when it stops through
something that is not the game. One line in its crontab, described in
`deploy/README.md` under "The watchdog on a second machine".

## The site

The game has pages of its own: a front page that says what it is and where to play, the
terms and notices, a support page, and the app itself. Inside Telegram the same pages are
each player's map, sheet and quest log, one tap from any scene. The game serves them from
its own address, so putting them on the internet takes one thing: a tunnel.

You need a domain, added to Cloudflare (the free plan does). Then:

```sh
paracosm site play.example.com
```

| It does | You do |
| --- | --- |
| Installs Cloudflare's tunnel program if it is not there | Nothing |
| Asks Cloudflare to sign you in | Open the address it prints in any browser, sign in, choose your domain |
| Makes a tunnel, points the address at it, runs it as a service | Nothing |
| Tells the game its own address and restarts it | Nothing |
| Checks that the address answers | Nothing |

The game still listens on this machine only, and the server still has no open port: the
tunnel dials out. Run the same command again at any time, with the same address or a new
one. `paracosm logs tunnel` shows what the tunnel has been doing.

The game listens on port 8787 unless another program on the machine already has it. Then
the command takes the next free one, points the tunnel there and says which. If a program
takes the game's port later, the game stays up on Telegram and tells you in the chat, and
running the same command again moves it.

Then, in Telegram, with @BotFather, for your bot (only you can do these):

1. Set its Mini App (the "main Mini App") to the site's address. That puts the map and
   the sheet one tap from any scene, lets a group's scene link to its table, and makes
   the bot eligible for Telegram's Mini App Store.
2. Set its privacy policy to the site's `/privacy` page.

An invitation now opens either door: `paracosm invite new` prints one link for the chat
and one for the site. The site stays closed to everyone without an invitation until you
open it (`paracosm switch app_devices on`), which waits for the launch.

The sign-in leaves a certificate in the administrator's home folder
(`/root/.cloudflared/cert.pem`). It can make tunnels and point addresses on your domain,
and is needed again only to point another address. Deleting it afterwards is safe:
`sudo rm /root/.cloudflared/cert.pem`. The running tunnel does not use it.

This command has not been run against Cloudflare itself. It follows Cloudflare's own
guide step for step and is tested against a stand-in that behaves as the guide says. If
it stops, it says what it was doing: paste that back to whoever builds the game.

## Moving the game to the bot your players know

The installer set the game up on a new test bot. When the pilot is ready for the bot
your friends already use:

1. In @BotFather: `/revoke`, choose that bot, and copy the new token. The program that
   ran it before stops working at that moment, wherever it is.
2. On the server:

```sh
paracosm takeover
```

It asks for the token, shows the bot's name, and asks you to type yes. Stories, players,
plans and Founder numbers stay exactly as they are: Telegram knows a person by the same
number whichever bot they talk to. If the game's checker is not satisfied with the new
bot, the old one is put back and the game restarts as it was.

## A week of looking after it

| When | What | How |
| --- | --- | --- |
| Each morning | Read "Yesterday in Paracosm" | It arrives in your chat with the bot |
| Each day, five minutes | Answer the desk | `/desk`, then reply to a card |
| Weekly | The "asked, shipped, next" post | `paracosm news draft`, rewrite it in your voice, `paracosm news post` |
| Weekly | A week of the Daily | `paracosm daily week`, read each chapter, `paracosm daily approve <n>` |
| Weekly | The numbers | `paracosm stats`, `paracosm gates` |
| Monthly | The books | `paracosm statement <file.csv> --month <YYYY-MM>` |
| Monthly | The disk | `paracosm doctor` warns when under 1 GB is free. What grows is pictures kept with stories, about a megabyte each: `du -sh /srv/paracosm/tables` |
| Before a week away | Say so | `/away 7`. Players who write are told when you are back |
| When the game has been changed | Bring this machine up to date | `paracosm update`. It fetches the newest version, with its pages, restarts, and says what is new since the version this machine had (`paracosm changes` lists it again; the list is `CHANGELOG.md`, written with each push). Fetching the code any other way changes nothing that is running. `paracosm walks`, `paracosm report` and `paracosm doctor --live` say when a newer version has been pushed than the one here |

While you are away the game pauses free play, pictures and sales by itself if a budget
line or an alarm says so, restricts an account that crosses a hard line, and refunds a
charge for something already held. It never bans for good, refunds anything else, or
deletes anything without you.

## The seed budget, as it stands

$100 was set aside for the one-off tests between starting to build and the public launch,
on top of everything else. This is what the build itself spent of it, to 26 December
2026. Every call is in [`prelaunch-spend.csv`](prelaunch-spend.csv), which holds tests
only: no player, and none of anyone's words.

| Line | Set aside | Spent on your keys | Spent from the bundled credit | What it bought |
| --- | --- | --- | --- | --- |
| The bake-off | $8 | $1.71 | $3.15 | Every model on the list played the same guided story, and was scored |
| Prompt tuning | $26 | $24.62 | $0.13 | Real models during the build: R-rated scenes, a host that began reasoning, a story played through the app, the six starter stories played through five times over, once more on the new dice rule, a described story played eleven times to find why one could not get past its first turn, and the fixed scenes asked of the three narrators in use, to see what kind of thing they call each choice and to mend a chapter's closing scene that one of them left without choices, and three described stories asked of the three opening writers to read the colours they choose, and asked twice more to read the house style they choose, and four short stories played through the app to see the people in them introduced with their faces, and 12 cents on 21 December asking the narrators and the referee in use for fixed scenes and made-up moves, to see that scenes now come in short paragraphs and that a typed move is said back as a button would put it, and $1.93 on 21 December on the plan writers and the narrators under a plan's two new parts (a choice put early, and the story's places): the six starter plans written again by the top writer, twenty plans asked of the cheaper writers, two new fixed scenes asked eighteen times, and each of the six new plans played once as a pilot player gets it, and 53 cents on 23 December on three of those stories played again with the early choice turned down, and 33 cents that day on one play-through each of the two new starter stories; and $2.18 that day on two Epics of five arcs each ($1.62) and on asking the nightly check's scenes of the two narrators in use with and without the rule that the hero is the player's (56 cents); and 34 cents that day on a hero made from a sentence: fifteen sentences, and two stories played as one; and 49 cents that day on three seasons of a world without end. On 24 December, after the owner's first play-through, $5.96 on twenty-four whole stories played by a model that types its own moves, to find why a typed story stopped making sense and to see that it now holds. And $2.90 that evening on ten more, once the owner's own story could be opened: to see what a step should be counted for, and that the line under a scene then says what the scene shows. And 58 cents late that night, after six readers had been through a story of the owner's own: its typed lines put to the referee again, and two whole stories played by a player who presses on the story, to see what the changes held. And 65 cents more that night on the same two stories played again, once the last scene had been changed for what the first round showed, with a last move that was read backwards put to two referees 23 more times. And, on 25 December, 30 cents: a story played to its last decision, and that decision staged by the real writer (19); and three leftovers of the story proof rounds put back to the real referees and the real narrator on the scenes they were found in (11). And 95 cents the same day on fourteen stories built from the game's own ideas, after your "surprise me" run: nine openings, a short story played for seven moves, two stories of six chapters played for ten, and two short stories played to their endings, read for what a built story says first and for the buttons the game adds. And 43 cents on 26 December on 662 scenes in the dark, asked of the everyday and the premium narrator on five wordings and the old one side by side, to word the game's own saying for the dark so that it is an aside, said once, and changes nothing else in a scene. Past nine-tenths of its line |
| Media tests | $19 | $16.98 | | Pictures, a chronicle, a voice, clips, the App Store's screenshots, and the video vendor: scenes and a longer cutscene. $8.08 of it went on 15 December, on 26 short test scenes across four of the vendor's models, to find why a scene broke down ([what they showed](../research/2026-12-15-scene-models.md)), 27 cents on pictures for the look's board, 22 cents on a scene and a face for each starter story in its house style, some drawn twice, and 21 cents on a short story played twice through the app with a picture for every scene, to see each picture come up in the place kept for it and how soon. Past four-fifths of its line, and 2 cents on 21 December on two trial maps of a story's world, to see whether a picture can be told where each place lies (it can), and 12 cents on 24 December on the face of a hero made from a sentence: seven faces, and a scene drawn from one of them. The same day, after the owner's first play-through, $5.45: some 230 test pictures to find why a picture left gaps in its frame and what the styles should be, six test clips to find why a clip did not move, this copy's faces and maps drawn again twice, and four whole stories played with every scene pictured, to see that the people in them are the people whose faces a player is shown. 24 cents of it was a mistake of the build's own: thirty pictures drawn a second time by a test script. And four cents on 24 December, for the longer clip's new writer, run on three scenes of the owner's own story (no clip could be made from them: the vendor's account had no credit). And 19 cents on twenty test pictures and two faces, to find why people smiled in scenes that gave them no cause. And 19 cents late that night: an ending drawn from two faces and a man the words only described, drawn with his face and without it (3 cents), and one scene made four times as a longer clip, to find why nothing happened in them (16 cents: the camera had been told to push in). And, on 25 December, 12 cents on a directed scene's pictures: the test scene's opening picture, and one story's last decision drawn four ways to find its frame. Past four-fifths of its line |
| Starter content | $9 | $5.42 | $3.35 | The six starter stories' hidden plans, written four times over as the way they are written changed, the Daily's first week, written twice, the faces of the thirty-six heroes of the starter stories, drawn twice and then a third time on 20 December with the whole head inside the picture (39 cents: nine trials of the wording, the thirty-six, and four drawn again as plainly adult), the faces of the twenty-three people in this copy's own plans, eight of them drawn again, and one starter story played to its ending twice through the app, with its pictures, for the App Store's screenshots (86 cents: the first telling showed four faults, and the second is the one in the store kit), the six starter stories' maps (5 cents), and the two starter stories added on 23 December: their plans, their opening pictures, their twelve heroes' faces with six drawn again, and this copy's faces and maps for them (62 cents). On 24 December the eight opening pictures and all forty-eight heroes' faces were drawn again in full colour (96 cents). All but spent |
| The pilot | $13 | | | Not begun: it is your players' |
| Payment tests | $10 | | | Not begun: it needs your bot and a few Stars |
| Nightly checks | $6 | $0.06 | | |
| Kept back | $9 | $0.39 | $0.28 | The second of the two new stories planned again, with its faces and map, once starter content had no room left. And, on 24 December, the App Store's eight screenshots made again in the full-colour look, from one real story (44 cents): you chose that the same day. And four cents for the faces of five of the shelf's heroes, drawn again at rest |
| **In all** | **$100** | **$49.18** | **$6.91** | **$56.10 spent, $43.90 left** |

On 24 December $19 was moved between lines, as the plan allows: $7 out of what was kept
back and $12 out of the pilot's line, which this build never draws on (your pilot runs on
your own server, in its own ledger), into prompt tuning ($11), media tests ($7) and
starter content ($1).

On 31 December you added $10 beside the seed, for one piece of work: checking a new
everyday narrator and, with it, a wider field of models
([what it found](../design/BAKEOFF.md#31-december-2026-a-new-everyday-narrator-and-a-wider-look)).
It has a line of its own, `ad_hoc`, which `paracosm budget` shows under its own heading
and which is in none of the totals above. $5.03 of it was spent, $2.40 on your keys and
$2.63 from the bundled credit, and $4.97 is left. Its calls are in the same file as the
seed's.

From here the spending is on your server, in its own ledger: `paracosm budget` shows it
line by line, tells you at half, at four-fifths and at the limit, and stops paid test
calls at the limit. `paracosm budget export <file>` writes the same kind of file for the
treasury. An entry made by hand in error is taken back with a second entry below nought
(`paracosm budget add media_tests -3.68 --note "entered twice"`): the ledger is only ever
added to, so the slip and its correction both stay in it. The budget closes at the public
launch.

## A story of yours that went wrong

When a story you played went wrong, say what you saw, and send the story itself:

```sh
paracosm story pack
```

It packs the newest story you have played into one file, and the bot sends you that file
in your own chat with it. Attach the file for whoever builds the game. A story begun a
moment ago with nothing played in it (as "Continue this story" begins one) is passed over,
and the command says so. `paracosm story` lists your stories by number, and
`paracosm story pack 2` packs the one numbered 2.

| In the file | What it is |
| --- | --- |
| `story.txt` | Every scene as you read it, with the move that led to it |
| `turns.jsonl` | Behind each scene: how your move was ruled and rolled, how the game steered the scene (a chapter closed, a last moment put, a decision come back to), what it asked to have drawn, which model answered and when |
| `pictures/` | Each picture and clip the story showed, fetched back from Telegram. And what was made and never sent (your hero's portrait, the still a clip was made from), for the day its maker keeps it |
| `media.jsonl` | For each of them, the words whoever made it was given |
| `faces/`, `map` | The faces of the story's people and its map, as you were shown them |
| `plan.json`, `state.json` | The story's hidden plan, and the story as it stands |
| `walk.json` | The scene you stepped into, if you did: the world as it was written, and what became of each try |

- **Your own stories only.** Nobody else's story can be packed.
- **It gives the story away.** Its hidden plan is in it, so it is not for posting anywhere
  public. It holds no key, no token, no chat or account of anybody's, and no address of
  anything.
- **Pack soon after playing.** What Telegram was sent, it keeps. What was made and never
  sent lasts a day.
- **A story played before 24 December 2026** packs with its words, its rulings and its
  pictures. The words each picture was asked for, and how each scene was steered, are
  written down from that day's version on.
- Once it is sent, no copy is left on this machine. `--keep` leaves one in
  `/srv/paracosm/packs`, for the game's own user alone.

## When something goes wrong

`docs/launch/INCIDENTS.md`. If a rights holder writes: `docs/launch/TAKEDOWN.md`.

## What has not been tried on the real thing

Everything here was built and tested against stand-ins for Telegram, for a server's
service manager and for Cloudflare. On the maker's own machine it has since run for real
(12 to 15 December 2026): the game on the real Telegram as a service, an update in place,
the site at an address of its own through one tunnel, and the video vendor's key taken by
`paracosm walks on`. That run found four things. Three are fixed: a port another program
held, which stopped the game from starting; scenes that were open with nobody they could
be offered to in a pilot; and the daily check of the vendor's count, which judged a day
from before the game had its key and closed scenes again at every restart. The fourth was
a test scene that did not load: the machine held the newest code and had not been brought
up to date with it (`paracosm update` does both). Brought up to date, the scene loaded,
in the phone's own browser and not in the one inside Telegram, and could not be played:
the picture answered late and held nothing still. Scenes were moved to another model for
that (step 8). `paracosm report` prints a summary that is safe to paste back to whoever is
building the game: no keys, no ids, none of anyone's words.

Still tried against stand-ins only: a Raspberry Pi, real Stars, everything about a real
phone, and fetching a story's pictures back from Telegram (`paracosm story pack`).

What was added on 23 and 24 December has run on real models from the build's own terminal
and in a browser at a phone's size, and not yet anywhere else: the two new stories, the
drawn map, a hero of your own (`/hero`, and the box under the faces in the app) with
their face, and long stories with a saga's people carried from arc to arc. None of it has
been seen in the real Telegram or on a phone. A hero's face was drawn for real and looked
at, and one of those real faces was looked at in the app's arch, where a hero is chosen
and on the Table, in a browser at a phone's size. That Telegram shows it as a picture
under the hero's card has been seen only against a stand-in.

A scene to step into was started, watched, ended and booked at the real video vendor on
the first model, and on the maker's own phone its picture was seen and was not playable.
On the model scenes run on now, **nothing has been run for real**: not the game's half,
not the page's, and not what a scene costs. The network this was built on carries no live
video and swaps every credential sent to the vendor for the account's key, so the first
real scene is the maker's own: `paracosm walks try`, opened in the phone's own browser.
What is known of the model comes from its maker's reference, the vendor's own example
app, and the stand-ins built from them. The longer cutscene has been made for real and plays in a browser; that
Telegram shows its file as a video has not been tried.

The scene at a story's last decision (25 December) has **not been run at the vendor at
all**, by anyone. What has run for real is its staging, once: one story played on the
real models to its last decision, and that decision turned into a moment by the real
writer and drawn by the real painter. Its page has run in a browser at a phone's size
against a stand-in for the vendor. Whether the model holds the moment still until it is
told what happens, and how closely it then shows the act, is known only from its maker's
own pages. `paracosm walks try act` is the first time it will be seen.
