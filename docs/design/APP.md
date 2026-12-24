# The app

One Expo project, `app/`, makes three builds from the same screens.

| Build | What it is | State |
| --- | --- | --- |
| Web | Telegram's table view (a Mini App), the site's front page, and its terms, privacy, content and support pages | Built and tested here in a browser |
| iPhone | The whole game for one player. The public launch | The screens are these. Purchases, Sign in with Apple, the age signal, notifications and the build itself (`app/ios.sh`, one command) are built, and none has run on a phone yet |
| Android | The same app | Configured, not released |

The app holds no rules. It talks to the game only through the API
([API.md](API.md)), and most of what it shows is the game's own answer drawn on a screen:
the board, the plans and the shelf are the same words the game says in
Telegram. A rule changed in the engine changes in the app without a new build.

## Screens

Five places are always one tap away, in a bar at the bottom.

| Place | What is there |
| --- | --- |
| Shelf | The Game Master's welcome, with nothing above it. The story in progress, with its goal. Today's Daily. Then, under a small heading ("On the shelf") and the Game Master's line on what the stories are, the starter worlds: each a card with its picture, its kind, its name, its own two lines in italics under the name, and who you are in it. Tapping one asks "Who will you be?": its ready heroes, each with their face in an arch, the first chosen already, and one lamplight button that confirms the player is an adult and begins Scene 1. A story with one hero begins at the first tap. (In a chat a first story begins in one tap and later ones ask: `docs/design/STORY-STRUCTURE.md`.) A box to describe a world of your own |
| Story | The goal and where the story stands, fixed at the top and never scrolled away. A story opens under its own picture, in one wide arch, with its name under it. A scene the game draws a picture for stands under that picture too, in a lower arch that is there from the moment the scene is: the picture comes up in it some seconds later, and nothing under it moves. Scenes with their dice, each in its paragraphs with air between them, under a small heading that names the place when the story has come to it, and with the name of anyone it introduces a little heavier where first said. Choices as buttons. A box to say what you do instead. Only the newest scene's choices can be taken, and they stay until the story moves on: a setting typed in the player's own words, or a look at the sheet, the rolls or how to play, asks nothing back and leaves them where they were (`takesOver` in `src/app/story.tsx`), as a chat leaves a scene's buttons on its own message. A scene that introduces someone says so under its words ("You have met", their name, and their face in a small arch where the game has one). An ending stands under the same picture in the same arch, with a small arch for each ending the story has and the ones found lit. A scene is read from its top (see "Where the reader is put") |
| Table | The quest log (goal, stakes, chapter, objectives, the clock), the map (one picture of the story's places, dark until they are found: a light and a name for each place the story has come to, a ring round the one it is in, a faint mark for each it has not reached, and how many are found; where the game drew no picture, the places the story has been as a list), each hero's sheet and bag (the five strengths a line each, what comes most easily first, with what each adds to a roll and what it is in plain words), the people the story has introduced, and the story so far. The people stand two abreast on a phone and three where there is room, each with their face in an arch, who they are in the story's own words, and where they were met. Someone with no face stands under the story's own light; where nobody has one they are a plain list. Nobody the story has not introduced is there (`docs/design/MEDIA.md` has where the faces come from) |
| Passport | Every ending found, each in the arch of its story; the ones not found yet as empty arches, which begin the story again. Then what was kept, as a collection: a small arch for each story, in its story's colours with the keepsake's name under it where something is kept, and empty with "Nothing kept yet" where nothing is, so that the collection shows what there is room for. A line under the heading says what a keepsake is. (In a chat the passport is a card of words. The app does not show that card inside the story: the Passport tab is its place.) |
| More | Community (who makes this, the board, the news, and a note to the maker), Plans, Settings (you, your stories, joining a Telegram account, deleting your account, signing out) |

The site's own pages (`/terms`, `/privacy`, `/content`, `/support`) open for anyone,
signed in or not. Their text is generated from `docs/legal/` at build time
(`npm run legal`), so the app and the repository cannot disagree.

## The first screen

Before anything of the player's is sent anywhere, one screen says that an AI writes the
story, names who their words are sent to (Anthropic, the model hosts reached through
OpenRouter, and fal for pictures and voice), says the game is for adults, and takes
agreement and age in one tap. Until that tap the app has asked the game one question
that carries nothing of the visitor's: where the game can be played.

## Who gets in

| Opened | What happens |
| --- | --- |
| In a browser, while the app is not open to everyone | The front page: what the game is, a button to the bot in Telegram, a button to the App Store once there is an address. Nothing is asked and nothing is kept on the device |
| With an invitation in the address (`/?s=inv-…`) | The first screen, then the game. The invitation lets one install in |
| On an iPhone, while the app is not open to everyone | The front page says the app is opening by invitation, and takes one: the code, or the whole link it came in, pasted. It points at no other place to play. An invitation is also taken from the app's own link (`paracosm://?s=inv-…`). This is how testers, and Apple's reviewer, get in before the app is opened |
| In a browser or on a phone, once the maker has opened the app | The first screen, then the game |
| Inside Telegram, from the button under a scene in a private chat | The player's own table view. They are signed in by Telegram's signed data and are not asked to agree again: they did, in the chat. The app shows the story and plays nothing; play stays in the chat |
| Inside Telegram, from the link under a scene in a group | That group's table and nothing else, for a player seated at it. Anyone else is told to take a seat first |

The app is opened to everyone with one command, `paracosm switch app_devices on`. It ships
off because nothing yet proves that an install is one device and not a script; the reasons
are in [API.md](API.md).

**The link in groups** needs the bot to have a main Mini App, which only the maker can set,
in BotFather (Bot Settings, Configure Mini App, with the site's address). The game reads
whether it is set from Telegram at each start, and shows the link only if it is. Telegram
does not allow the private chat's kind of button in a group.

## Signing in, and what is kept on the device

- **An install's own secret.** Made the first time the app runs: 32 random bytes. On a
  phone it lives in the keychain; in a browser, in local storage. The game keeps only a
  hash of it. There is no password and no email.
- **A session token**, kept beside it, good for 30 days and replaced without a word when
  the game no longer knows it.
- **That the player agreed.**

Nothing else is kept: no story text, no analytics, no advertising id. Signing out forgets
the token. Deleting the account is in Settings and is done by the game, not the app.

## What the game says that is not a scene

The game does not always answer with a scene. The doors may be closed, there may be a
line, a plan may offer a choice of length first, an allowance may be used up. Whatever it
says is shown where the player is, in the game's own words and with its own buttons: on
Home in place of the shelf, with a way back; on the Story screen under the story. The app
never guesses that a story began.

## Notifications

On an iPhone the game can tell a player three things while the app is closed, and nothing
else: the maker has answered a note of theirs, a chronicle they asked for is ready, and,
for a player who asked to be reminded, a story has been left waiting. Each is a fixed line
of the game's own. A notification shows on a locked screen, so none ever carries a story's
title, a name, or a word that anyone wrote.

- **Asking.** Once, on the Story screen, after a story has ended, and never at first
  launch. Saying yes there also asks for the reminders, and the card says so. "Not now"
  asks the phone nothing, and the card does not come back. Settings has the one button
  that turns notifications on or off afterwards. Reminders are their own choice, under
  You.
- **What the app does.** Each time it opens, a phone that has said yes hands the game the
  address its maker gave it (`src/lib/push.native.ts`, the only file with the phone's
  notification code). A tapped notification opens the Story screen, where what it was
  about is waiting. One that arrives while the app is open is not shown over the story:
  the screen fetches what the game said instead.
- **What the game does.** `engine/src/paracosm/notify/push.py`. Whenever the game speaks
  at a table unasked it notes so. If that table is in the app, the switch is on
  (`paracosm switch app_notifications on`) and the player has not used the app in the
  last two minutes, each of their phones at that table gets one send through Expo's push
  service. A quarter of an hour later the game asks what became of each send, and lets go
  of an address the phone's maker calls dead. A send that cannot be made is tried three
  times and then dropped.
- **In a browser, and inside Telegram:** nothing. The web build carries none of this code
  (`scripts/site.sh` fails if it does), and Telegram tells its own players.

What the game says unasked is in the table's feed whether or not a phone was told: the
Story screen fetches it whenever the app comes back to the front. That includes the
maker's answer to a note written in the app, which until now was delivered only to
Telegram chats.

## Pictures, clips, voice and the dice

- **Pictures that last.** The picture service deletes what it made a day later. Most
  pictures are of the moment and go with it: after a day the feed stops listing them. The
  picture a story of the player's own opens on, the one a story ends on and the chapters
  of its chronicle are made to be kept, so the game copies them into the table's own
  folder (`engine/src/paracosm/store/mediastore.py`) and the app fetches them from
  `/v1/kept/...` with the player's sign-in. They are handed to that table's player and to
  nobody else, nothing in between may cache them, and they go when the story is deleted.
  They are not in the nightly backup: a restored chronicle reads, without its pictures.
- **One portrait a story.** On every platform the hero's portrait is kept beside the
  story, and the hero is drawn from that one portrait for as long as the story lasts.
  A hero of the player's own, on a plan that draws faces, has one face for every story:
  drawn when they are made, kept in the game's own folder for them (not a table's), and
  fetched from `/v1/kept/hero/...` the same way (`docs/design/STORY-STRUCTURE.md`, "A
  hero of your own").
  Before, a new portrait was drawn each day, when the picture service had let go of the
  last, and a face drawn again is not the same face. Checked once for real: a kept
  portrait handed back to the service gave the same woman in a new scene.
- **Clips and voice** play in the story (`src/components/media.tsx`). Nothing is fetched
  until "Watch" or "Listen" is tapped, so a long story is not a screen full of players.
  A voice plays even with the phone's ringer off, because it was asked for.
- **The dice are felt.** One tap from the phone when a move's reply carries a roll
  (`src/lib/feel.ts`). In a browser, nothing.

## The iPhone build

`app/ios.sh` is the whole of it: one pasted line that builds the app on Expo's machines
and sends it to TestFlight ([`app/README.md`](../../app/README.md) has the line). What
the build declares to Apple is in `app/app.json`, said outright and not left to defaults:

| Setting | What it says, and why |
| --- | --- |
| Sign in with Apple | So that a new phone finds its account |
| The age-range entitlement | So that the phone's own word on its holder's age may be asked, where the law has apps ask |
| Notifications, and no background modes | The three fixed lines of the section above. Nothing runs while the app is closed |
| Encryption | Only the phone's own https, which is the answer that needs no export paperwork |
| Network | https only. The development build alone may talk to this machine's own network |
| The microphone sentence | The audio package contains recording code the app never calls, and Apple's upload check wants a sentence wherever such code exists. It says the truth: the app never records |
| The privacy manifest | Apple does not read the ones inside packages, so the app declares theirs: settings storage, file times, time since boot, free disk space. No tracking, and nothing collected by the app's own code |
| Not an iPad app | One layout, at phone size |

`node scripts/ios-check.mjs` (which `ios.sh --check` runs) asks Expo's own tool what
those settings come to in the build, and holds each line against what it must be. It
reads the privacy manifests of the packages actually linked and fails if the app's own
leaves out a reason one of them gives, so a package added later cannot leave it stale.

What is sent to be built is the app's folder alone, less what its `.gitignore` names.
`eas.json` holds one profile: build numbers kept by the build service and raised each
build, and the game's address given to the build as `EXPO_PUBLIC_API_URL`.

## The look

Chosen by the owner on a board ([BRAND.md](BRAND.md)); what is built of it so far is
listed there.

| Part | Where | What holds it |
| --- | --- | --- |
| Colours and typefaces | `src/constants/theme.ts`. By itself the app is ink and lamplight. Each weight of a typeface is a file with a name of its own, so a style names its face and never a weight | `Fonts.*` is the only way a face is named |
| A story's own colours | `src/lib/look.tsx`. One look is worn at a time by everything on the screen. The story screen and its table say which (`useWear`), from what the game sends (`look`, in [API.md](API.md)); everywhere else the layout puts the quiet look back. A component that is drawn inside a story takes its colours from `useColours` and its styles from `makeStyles`, never from the theme's own constants | `tests/look.test.tsx`; the browser test sees the page change colour in a story and change back |
| The typeface files | `src/lib/fonts.ts`, loaded once in `src/app/_layout.tsx`. On the web each name is followed by faces every device has, so a slow or missing file falls back to something of the same kind | The built pages carry the faces' licence (`public/fonts-licence.txt`) |
| The mark and the name | `src/components/mark.tsx`. The name's letters are outlines (`wordmark-path.ts`), generated once from the face | |
| The Game Master's lantern | `src/components/lantern.tsx`, beside what it says outside a scene (`Said`) and beside an aside | |
| Icons | `src/components/icon.tsx` draws `icon-paths.ts`: the app's places, the goal, the hero, the clock, the roll, and the twenty kinds of thing a hero does, with a plain mark, a decision and a refusal | A name the app has no drawing for draws nothing, and is never an error. An engine test (`test_kinds.py`) holds the drawings to the game's list |
| What the Game Master tells | `Told` in `src/components/ui.tsx`: the book face, on the page itself and not in a card | |
| A card of the game's | `cardBlocks` in `src/components/reply-view.tsx`: a short line that a chat leads with an emoji is set as a heading, and the emoji is left to the chat | `tests/story.test.tsx` |
| The arch | `src/components/arch.tsx`, the one shape a picture is ever cut to: a story on the passport, the wide one a story opens and ends under, and the lower one over a scene (`rise` says how tall it stands for its width). With no picture it is filled with the story's own colours. An arch that stands before its picture does (`rises`) is a shade off the page, so that its shape is seen while it waits, and its picture comes up over the story's light in half a second once it has loaded: at once where the device asks for less movement (`src/lib/motion.ts`). A picture that never loads leaves the light | `tests/passport.test.tsx`, `tests/story.test.tsx` |
| A story's opening | `ReplyView`, for the one scene the story screen says is the story's opening (`openingOf` in `src/app/story.tsx`: the newest scene that says the goal). It stands under the story's picture in the wide arch, with the story's name under that, as the board drew it. The picture is the one the game sent after the opening, which in a chat is a message of its own; here it is drawn once, over the scene, and its own place in the story is left empty. A story from the shelf has its picture from the first moment (the feed's `art`). A story someone described is drawn one as it begins: until it comes the arch holds the story's own light, and nothing moves when it does | `tests/story.test.tsx`; the browser test finds the arch and the name under the goal |
| A scene under its picture | `hang` in `src/app/story.tsx` sets each picture over the scene the game says it is of (`of`, in [API.md](API.md)), and that picture's own turn is then no card. `standsUnder` says what a scene in the middle of a story stands under: its picture; an arch with nothing in it yet, where the game says a picture of it is being made (`pictured`) and it is the newest scene; or nothing. `ReplyView` draws the arch first, then how the dice fell, then the telling, as the board drew it. **A place is kept only over the newest scene.** The game shows a picture only while its scene is the one on screen, so a place still empty when the story moves on is given up as the page turns, and a picture that slips through after that is shown nowhere: over a scene already read it would push down the words being read, and under the next scene it would pass for that one's. An ending's own picture stays a card under it, since an ending stands under the story's picture. A picture from a game too old to say what it is of is placed only where a story opens, by where it comes. One case is left as it falls: a scene shown again (the player typed LOOK, or a number that is on no button) is a newer scene to the page, so a picture still on its way to the scene it repeats is not shown | `tests/story.test.tsx`, `tests/look.test.tsx`; the browser test holds a picture back at the door, measures the page, lets it in and measures again |
| Who will you be? | `src/components/hero-choice.tsx`, shown by the shelf (`src/app/index.tsx`) in place of itself, in the story's own colours. Up to four heroes stand two abreast, as drawn; more stand three abreast, so that all are seen at once. The button is pinned under them, and over it one line says what the one chosen is best at and what that strength is in plain words ("Mira is best at Wits: sharp eyes, quick thinking."): a face's tile has room for the strength's name and no more. The one chosen is said to a screen reader as a choice among several. Under the faces, where the game can make one, a line ("Describe someone of your own") opens a box: a sentence written there is sent to the game (`POST /v1/hero`), and whoever comes back stands last, marked "Yours", and is chosen. When the game will not make them, its own words are shown and the box stays open | `tests/home.test.tsx`, `tests/look.test.tsx`; the browser test chooses, goes back, describes someone, and begins |
| An ending | `ReplyView` in `src/components/reply-view.tsx`: the arch from the feed's `art` and `look`, the count of endings as small arches (`endings`, in [API.md](API.md)), and its buttons laid out by what each does (`EndingChoices`): going on is the one lamplight button, the scene and the chronicle share a row, the three ratings share a row, telling another story is a line. A button it does not know keeps a row of its own, so nothing the game offers is ever dropped | `tests/story.test.tsx`; the browser test counts the arches at a real ending |
| The app's own pictures | `scripts/icons.mjs` draws the icon, the splash and the page's icon from the mark | |

The app writes no emoji of its own and shows none of a chat's. A choice in a story is
drawn as the kind of thing it is, which the game sends with it (`kind`, in
[API.md](API.md)); one of the game's own buttons is drawn by what it does, or stands as
words alone.

## A move

Every move carries an id the app invents. If the connection drops, or the game is
restarted in the middle of the turn, the app asks again with the same id and is given the
same turn: a move is never played twice and never lost. While the game is still writing,
the app shows what the game says it is doing ("rolling", "the Game Master is writing").

## Where the reader is put

A scene is read from its top. So:

- **The game's answer to a move is shown from where it begins**: the place of its
  picture where it is to have one, then the roll, then the words. After a story's last move that is its ending, with the card to pass on under
  it. If what was said is shorter than the screen, the page rests at its foot, which is
  the same place.
- **Opening the screen**, the reader is put where the newest scene begins, with whatever
  came after it below.
- **While the game is writing**, and when it says something that is not a turn of the
  story (a limit reached, something gone wrong), the page goes to its foot, where that
  is said.
- **Anything else that arrives** (a card, "your scene is ready", a picture that is a
  card) is followed only by a reader who is already at the foot of the page. Anyone else
  is reading, and is left where they are. A scene's own picture adds nothing to the page
  when it arrives: its place was there already ("A scene under its picture", above).

As first built the page went to its foot whenever anything was added. Played for real on
16 December, that entered an ending at the card under it and a long scene at its
buttons, and a picture that arrived a few seconds after a scene's words carried the
words off the screen. `settle` in `src/app/story.tsx` is the whole of it; which turn is
meant is `firstSaid` and `newestScene`, which are tested by themselves, and the browser
test measures where the page comes to rest at an opening, after a move, at an ending,
when the card arrives under it, and on coming back from the table.

The newest scene may still be owed its picture: the game draws a picture after the
scene's words. That is so where the game says a picture of the newest scene is being made
and none has come, or a story has only just begun with no picture of its own on the shelf
(`owedItsPicture`). Then two things follow.

- **The screen looks again as it opens**, as it does after every move
  (`src/lib/later.ts`). It does not look again on opening at any other time.
- **It looks closely.** The picture's place stands empty until the screen has looked, so
  while a picture is owed the looks come at three seconds and then every two and a half,
  for half a minute at most; then, or as soon as the picture has come, they are the usual
  ones (`WATCH`). Played on the real picture service on 16 December 2026 with only the
  usual looks, a picture that took 2.3 seconds to draw was seen at 5.4, and the first of
  a story, which waits for the hero's portrait to be drawn first, at 21. Played again
  with the close looks: 3.9 seconds for a picture drawn in 2.2, about 9 for one drawn in
  6.6, and 11.5 for the first. In both, each of the seven scenes kept its place, and
  nothing on the page moved when its picture came. A quick picture is caught by the first
  close look, so such a move asks the game for no more than a move without a picture.

A picture that has not come a minute and a half after its scene is not coming (the game
gives the picture service half that), and nobody goes on looking for it. That is judged
by the game's own clock, which the feed sends as `now`, and not by the device's. Its
place is kept all the same, while its scene is the newest.

## Where things are

```
app/
  src/app/         the screens, one file each (expo-router)
  src/components/  the first screen, the front page, a reply drawn, the bottom bar,
                   the mark, the lantern and the icons
  src/lib/         api.ts (the one client), session.tsx (who is playing), store.ts
                   (what is kept on the device), telegram.ts (what Telegram hands over)
  src/content/     the legal pages, generated from docs/legal/
  assets/images/   the icons, drawn by scripts/icons.mjs
  public/          files the built pages carry as they are (the typefaces' licence)
  scripts/         e2e.sh (the browser test), legal.mjs, icons.mjs
  tests/           component tests, and the browser test
```

## What has been checked, and how to run it

From `app/`, after `npm install`:

| Command | What it shows |
| --- | --- |
| `npm test` | 226 component tests: the client (a move by id, asking again, refusals), the first screen and every way of getting in, the front page, beginning a story from the shelf and what is shown when the game says no or asks something first, the story screen's goal header, the table screen for a private chat and for a group, the story's map on it, the terms and notices, the Plans screen with the store stood in, deleting an account and reporting a scene, Sign in with Apple and the age signal, notifications, and pictures, clips, voice and the dice |
| `npm run typecheck` | The TypeScript compiles |
| `npm run e2e` | Builds the pages, starts the engine on stand-in models (no keys, nothing spent) serving them from its own address as a server does, and drives them in a real browser at phone size: 196 checks. A scene's picture comes from a stand-in for the picture vendor, three seconds after it is asked for (`paracosm api --fake-llm --stand-in-pictures 3`, which answers with pictures the game already serves) |
| `npm run site:check` | The pages committed in `site/` are what the app builds now. The build names each module by its path, so the same source gives the same files on every run and every machine |
| `bash ios.sh --check` | The types, the component tests, and what the iPhone build will declare to Apple (15 lines), on any machine and with no account |

The browser test, in order: a visitor finds the front page, is asked nothing, and its
button leads to the bot; an invitation lets its holder in and nobody after them; the
maker opens the app; a new player reads the first screen, picks a story, sees the goal on
top, taps, types an action, plays to a real ending, and is handed a card to pass on; the
table shows their hero and the map; the passport holds the ending; coming back, they are
not asked to agree again; the same build opened with data signed by a test bot's token
signs in as that Telegram user and shows the table view; data Telegram did not sign signs
nobody in; and the browser's console stayed clean.

To look at it yourself: `npm run try` in `app/`. One command starts a game of its own on
stand-in models and the app beside it, and Ctrl-C stops both.

## What has not been checked

- **A real phone.** The keychain, haptics, the keyboard over the input, the safe areas of
  a real iPhone: none of that runs in a browser. It is the checklist for the maker's own
  phone, `docs/launch/iphone/CHECKLIST.md`.
- **The build service and Apple.** `ios.sh` has run to its end only against a stand-in
  for the build tool: the machine it was written on can reach neither.

What has been checked on real services: whole stories, played in a browser at an
iPhone's size through these pages, on the real models and the real picture service, from
the shelf to the ending and the passport (`scripts/store-shots.sh`; the App Store's
screenshots in `docs/launch/iphone/screenshots` are the latest of them). Each found
faults no stand-in could. On 14 December: with scenes that take seconds to write, the
app could be told of a scene before it existed and then never show it. That is mended,
and the drill's phones now look in the middle of a move the way the app does. On 16
December, with pictures that arrive after the words and scenes as long as real ones: a
story opened on a page of words with its picture nowhere, and the page went to its foot
at every arrival ("Where the reader is put", above).
- **The real Telegram.** Opening as a Mini App was tested with data signed the way
  Telegram documents, against a stand-in. Whether the button under a scene opens it, and
  whether the group link hands over the table's name, wait on the maker's bot.
- **The tunnel.** The game serves the pages itself (`site/`, read into memory at start;
  `engine/src/paracosm/api/site.py`), and that is tested in a real browser. Carrying an
  address to it is `paracosm site <address>`, which follows Cloudflare's guide and is
  tested against a stand-in for Cloudflare's program, never against Cloudflare itself.

## Not built

- A check that an install is one real device. Sound of the game's own.
  (Built since, and not yet run on a phone: purchases and restoring them,
  `docs/design/PURCHASES.md`; Sign in with Apple; the store's age signal; deleting an
  account from the app, which also clears the device; "Report this scene";
  notifications; clips and voice played in the story; the dice felt.)
- An invitation that opens the iPhone app by being tapped (a universal link). On a phone
  an invitation is pasted into the app's first screen, or rides in the app's own link
  (`paracosm://?s=inv-...`).
- Playing a group table in the app. Tables are played in Telegram; the app shows them.
- An emblem for each player. It was drawn on the look's board and is kept for after
  launch (`docs/launch/COMMUNITY.md`, "Kept for after launch"). (A hero of the player's
  own has a face where their plan draws faces, since 24 Dec: the hero choice and the
  Table show it, asked for with the player's sign-in.)
- Playing the Telegram chat's own story from inside the Mini App.
- A front page with pictures. It says what the game is and where to play it, in words.
- Translations. Every line the game says comes from one catalogue in the engine; the
  app's own few lines are in its screens.
