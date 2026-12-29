# What is new in Telegram's Bot API, and what the game takes from it

Read on 28 December 2026 from Telegram's own pages: the Bot API change log, the Bot API
reference, the guide to bot features and the guide to widgets. The owner asked whether
the game uses everything it should.

**The short answer.** The newest version is still Bot API 10.5 (22 November 2026), the
one the game's Telegram layer was written against on 12 December. Nothing the game calls
has changed or been withdrawn. But 2026 added a good deal that the game was not using.
Two of those things were plain gains and were built at once. Seven more change what a
player sees: the owner chose all seven the same day (Review 13, below), and all are built.
Four of them are on for everyone, and three are switched off until the owner has seen
them on a phone, each with one command to try it. The rest was looked at and left, with
the reason beside each.

**What could not be checked.** Nothing here was run against the real Telegram: this
build has no bot of its own. Everything was built from Telegram's documentation and
tested against the game's stand-in for Telegram.

**Corrected on 29 December, after the owner's first real run.** Two of the three things
that waited for a phone were tried on the owner's own bot.

| Tried | What Telegram did |
| --- | --- |
| `paracosm try scene` | All three ways work: a scene sent as one rich message, a scene put in place of a waiting line (the one thing Telegram's pages did not settle), and its picture put into the same message |
| `paracosm try roll` | Refused: `Bad Request: INPUT_MEDIA_WIDGET_NOT_ALLOWED` |

**The drawn roll cannot be sent by any ordinary bot at present, and this note was wrong
to offer it as ready to try.** Telegram's pages say a widget can be sent to a private
chat, and do not list that refusal; they said so on 28 December and say so today. This
note went by them. The people who keep the Bot API say otherwise in their own tracker
(tdlib/telegram-bot-api, issue 947), which a search for the method's name finds at once
and which was not searched for then:

| When | What they said |
| --- | --- |
| 13 November 2026 | "currently, general bots aren't allowed to use widgets even in private chats" |
| 17 November | Not for owners with Premium either |
| 21 November | Whether ordinary bots will be allowed again "is unknown at this point". Whether there is a way to apply or qualify: "There is no" |
| 24 November | "Currently, it is impossible to enable widgets in production" |
| 10 December | "Widgets still can't be used in production" |

Widgets were opened to every bot on 9 November and closed four days later, after
reports that a widget could run code on the phone or computer that showed it. Telegram's
founder disputes those reports. Widgets already in chats still work.

What this changes in the game: nothing a player sees. The drawn roll was built switched
off, a roll Telegram refuses is said in words, and the stand-in Telegram now refuses as
the real one does so that this stays tested. `paracosm try roll` says what the refusal
is, and that nothing is wrong with the bot. It costs nothing to run again another week.

The lesson kept: a thing built from a vendor's pages alone is searched for by its
method's name in the vendor's own tracker before it is offered, not after.

**Review 15, the same day: a bar in the roll's line meanwhile.** Asked what should stand
in the drawing's place while Telegram refuses it, the owner chose "A bar in the line":
the die's twenty faces in ordinary characters under the roll's words, the same idea as
the bar the app draws. The other choices were to leave the roll as words, or a small
picture of each roll sent as a photograph.

```
🎲 Read the scratches on the brass: needed 9, rolled 16. It works.
░░░░░▒▒▒▓▓▓▓▓▓▓█▓▓▓▓
```

| | |
| --- | --- |
| What it is | A pale character for each face that fails, a middle one for each that works at a cost, a dark one for each that works, and a solid one where the die fell. Twenty characters every phone has, sent as ordinary text: nothing Telegram can refuse a bot |
| Where it stands | Under the roll's words, upright, in the line a chat shows while the scene is being written and in the scene itself, set plain or as one rich message |
| Who is sent it | Nobody, as the game ships. `paracosm try roll` sends three samples to the maker's own chat and changes nothing. `paracosm set telegram.roll_bar maker` then puts it under every roll in the maker's own chat alone, `all` in every private chat, `off` takes it away |
| A table | Has none. Its rolls are several to a round |
| Beside the drawn roll | Where both are asked for and Telegram takes a drawing, the drawing stands in place of the words and the bar. Where it refuses, as now, the roll is said in words with its bar |
| Its explanation | One sentence, added to what the Game Master says of a player's first roll, and only where there is a bar: "The bar under a roll is the die's twenty faces: the pale ones fail, the dark ones work, and the solid one is where it fell." The owner read and approved it on 29 December |
| Not known | How the four characters look in each Telegram app and each phone's own type. That is what the three samples are for |

## The versions, newest first

| Version | Date | What it added, in brief |
| --- | --- | --- |
| 10.5 | 22 Nov 2026 | A bot can change its own settings (`setMySettings`). A bot's owner can invite up to ten people to the bot at once. `getMe` answers with a fuller description of the bot |
| 10.4 | 9 Nov 2026 | Widgets: a small drawn, interactive block inside a message. A private reply to anyone who taps a button, in any chat. Second usernames ending in "game" or "ai" for owners with Premium |
| 10.3 | 24 Aug 2026 | Buttons inside rich messages, folding quotations, tables. A private message shown in place of the one that was tapped. Disabled buttons. A reply box on a message that has buttons |
| 10.2 | 14 Jul 2026 | Private ("ephemeral") messages and commands in groups, seen only by one member and the bot. Pictures inside rich messages. Communities. Updates about a subscription's changes |
| 10.1 | 11 Jun 2026 | Rich messages: headings, lists, tables, pictures and folding blocks in one message, and a way to stream one as it is written |
| 10.0 | 8 May 2026 | Guest mode: a bot answers a mention in a chat it is not in. Photos that move ("live photos"). Bots may see some messages of other bots |
| 9.6 | 3 Apr 2026 | Bots that make other bots. Larger polls |
| 9.5 | 1 Mar 2026 | A date or time shown in each reader's own clock and language. Streaming a message as it is written, for every bot. Tags beside a group member's name |
| 9.4 | 9 Feb 2026 | Coloured buttons, and a drawn icon on a button. A bot can set its own picture. Custom emoji for bots whose owner has Premium |

## What the game already used

| From | What | Where |
| --- | --- | --- |
| 9.4 | A bot sets its own picture | `paracosm look` |
| 10.2 | Updates about a subscription | The Stars subscriptions (switched off until the owner turns payments on) |
| 9.1 | The bot's balance of Stars | `paracosm reconcile`, which sets the game's books beside Telegram's |
| 9.3 | Knowing whether topics are on in private chats | `paracosm doctor` (they add a 15% fee to every sale) |

## Taken up now

**1. The game sets its own group privacy and topics (10.5).** The game needs two of the
bot's settings a certain way: group privacy on, so that a table's talk is never sent to
the bot, and topics in private chats off, because they add a fee to every sale. Until
November only a person could set them, in @BotFather. The game's checker could only say
what was wrong, and setup stopped until it was put right by hand. Now
`paracosm doctor --live --fix` sets both, and so do setup and every update. It sets only
what is wrong, believes only what Telegram says afterwards, and when Telegram refuses it
falls back to saying how to do it by hand. One thing Telegram still asks of a person:
after privacy is turned on, the bot has to be taken out of each group it is in and added
again, and the checker says so.

**2. People the maker picks in Telegram are let in and welcomed (10.5).** A bot's owner
can open `https://t.me/botinvite/<the bot>` and pick up to ten people. Telegram then
tells the bot who was picked and lets it write to them first. The game lets each one in,
as it does the holder of an invitation, and sends the welcome as if they had pressed
Start. No link is sent and no code is typed. It counts only when the one who picked is
the account the game knows as its maker. The game says the address whenever an
invitation is made (`/invite` in the maker's chat, `paracosm invite new`). Telegram's
pages do not say whom such a message names as its sender, so the game goes by the chat
the message stands in, which is the invited person's own.

## Worth taking, and the owner's to choose

Each changes what a player sees, and none could be seen on a real phone from here.

| # | What | What a player would get | What it costs or risks |
| --- | --- | --- | --- |
| 1 | **Private answers at a table** (10.2 to 10.4) | In a group, `/sheet`, `/help` and `/report` are answered where they are asked, and only the one who asked sees the question and the answer. Today a hero's sheet is printed for the whole table, and reporting a scene is done in front of everyone | Telegram does not promise such a message always arrives, and it must be sent within 15 seconds of the tap or the command. Needs a recent Telegram app |
| 2 | **The roll, drawn in the chat** (widgets, 10.4) | In a private chat, a roll is a small drawing above its scene: the twenty faces of the die in a row as the app draws them, the face it landed on, and the arch lit when it works. The phone ticks as it lands. Under it, the same line of words as today | One more message for each turn that rolls. Private chats only, for now. A widget cannot be forwarded. An older app shows the words alone |
| 3 | **A scene as one message under its picture** (rich messages, 10.1 to 10.3) | The picture stands inside the scene's own message, over its words, with the place as a heading and the choices under it, as the app shows a scene. Today the picture is a message of its own that arrives after the buttons | The largest change of the four: every scene's message is made another way. How each Telegram app draws a heading or a footer is theirs, and an older app may not show such a message at all |
| 4 | **An old scene keeps the choice that was made** (disabled buttons, 10.3) | When the next scene arrives, the last one loses its buttons, as now, except the one that was taken, which stays greyed. Reading back, the chat shows what was chosen | Small. An older app may show the button as live; a tap on it is refused, as today |

Smaller things of the same kind: a date in each reader's own clock and language (9.5),
where the game says "it renews on" or "the next one opens"; a coloured button for a
story's deciding choice (9.4), which the look's plan of 15 December kept for after the
board; and an ending's picture and clip as one photo that moves (10.0).

## What the owner chose (Review 13, 28 December)

| Asked | Answer | Where it stands |
| --- | --- | --- |
| Private answers at a table | "Yes, personal ones": a player's own sheet, the help, a report of a scene, the terms and the privacy note are for whoever asked. What the table shares (the goal, the recap, the rolls) stays in front of everyone | **Built.** The table's command menu marks those five as their sender's own, so Telegram shows the command to nobody else, and the game answers where only the asker can see, in one message. A button under such an answer (a report's two) is answered the same way. A command sent in front of the table, as an older app sends it, is answered in front of it as before, and so is anything Telegram will not send privately. `paracosm set telegram.private_answers false`, then `paracosm doctor --live --fix`, takes the marks away again. Telegram gives a bot fifteen seconds to answer such a command, and does not promise the answer arrives |
| The roll, drawn in a chat | "Send one to my chat first": built switched off, with one command that sends a sample to the maker's own chat | **Built, switched off, and refused by Telegram for now** (29 December: see the correction at the top). `paracosm try roll` sends three samples to the maker's chat and changes nothing. `paracosm set telegram.roll_drawn maker` then draws every roll in the maker's own chat alone, `all` in every private chat. The drawing is 1,129 bytes of the 4,096 Telegram allows. It stands above its scene, with today's line of words as its caption, and the scene does not say the roll again. Where Telegram will not take it, the roll is said in words as before. Never at a table |
| A scene as one message under its picture | "Build it for me to try": switched off for players, with one setting that turns it on in the maker's own chat alone | **Built, switched off. Tried on the owner's bot on 29 December: all three ways work.** `paracosm try scene` sends a sample scene to the maker's chat the three ways the game would have to, and says what Telegram made of each: a scene sent whole, a scene put in place of a waiting line (how the game puts every scene, and the one thing Telegram's pages do not settle), and its picture put into the same message. `paracosm set telegram.rich_scenes maker` then sets every scene and ending that way in the maker's own chat alone, `all` in every private chat. The place is a heading, the telling is in paragraphs, where the story stands is the footer, and the buttons are under it as before; the picture goes into the scene's own message, over its words, when it is drawn. A scene Telegram will not set that way arrives as it always did, and a picture it will not put there follows the scene as a message of its own. Never at a table |
| An old scene keeps the choice that was made | Yes | **Built.** In a chat of one, the scene left behind keeps the one button that was tapped, greyed, and loses the rest. A table's buttons are everyone's, so a table's scene keeps none: its round line says who chose what. Where Telegram refuses such a button the scene is left bare, as before |
| A coloured deciding button | Yes | **Built.** A choice an ending turns on has a coloured button, and no other button has. The colour is the one Telegram calls primary, the app's own accent, and never green or red: a decision is not right or wrong |
| Dates in each reader's own clock | Yes | **Built.** Where a plan's or a payment's line says a date ("it renews on", "it starts afresh on", "it runs to"), a chat is sent Telegram's own date: each reader sees the day by their own clock and in their own language, and an older app shows the game's words, "14 January". The line carries the moment beside its words between marks that mean something to the game alone; only Telegram's HTML turns them into its date. The app, a terminal, a packed story, a button, a toast and everything about money are given the words, and the real client will not put a mark on the wire. "The next one opens in two days" was already said with no clock to get wrong, and is as it was |
| An ending's picture that moves | Yes | **Built, switched off.** Where it is on, an ending's short clip is put into the ending's own picture when it is ready: one photo that plays when it is touched, where they were two messages. `paracosm set telegram.live_endings maker` does it in the maker's own chat alone, `all` in every chat. It is off until then because nobody has seen one: a clip that plays by itself in a chat may read better than a photo that waits for a touch, and that is the owner's to judge on a phone. Telegram takes ten seconds and ten megabytes for the moving half, and only a file, so the clip is fetched from the vendor's own host first. The longer, 22-second clip is not such a file and is sent as before. So is any clip Telegram will not put there, and any clip of a chapter. Where an ending stands as a rich message its picture is inside that message, and its clip follows it as before |

The owner also asked what else could be done. In the order they would be worth taking:
a private word at a table (the Game Master tells one player what only their hero
notices, with the same private messages); each player's own chances shown to them before
they choose at a table, where today the buttons are shared and a player learns their
chance only after choosing; more drawings in a private chat of the kind the roll is (the
hero's sheet, the passport's arches, the goal and the clock as a small header that
changes in place); and the two things for reach in the table below, guest mode and a
second name for the bot.

## Looked at and left

| What | Why it is left |
| --- | --- |
| Streaming a scene as it is written (9.3, 10.1, 10.3) | The game checks a scene before anyone reads it: its length, its outcome, and that nothing hidden has leaked. A scene streamed as it is written is read before it is checked. The owner also chose to leave slow turns as they are (Review 12) |
| A reply box on a message that has buttons (10.3) | At a table it would open the reply box for everyone under every scene, and whatever anyone then typed to a friend would be sent to the bot as a reply. The game is built on the opposite: only what is addressed to it reaches it |
| Drawn icons in chats (custom emoji, 9.4) | Decided already (Review 2): drawn icons in the app, emoji in a chat. They would also need Premium on the owner's own account |
| Tags beside a member's name (9.5) | The bot would have to be an administrator of the group, and an administrator is sent every message: the game stays an ordinary member so that privacy holds |
| Guest mode (10.0) | For reach, later: anyone could call the Game Master into any chat with a mention and get one reply. It speaks in chats the game was never added to, in words the owner has not approved, and while the doors are closed a stranger could not play anyway. Worth a look when the doors open |
| A second username ending in "game" (10.4) | The owner's to do, in Telegram, and it needs Premium. It would give the bot a name that says what it is |
| Communities (10.2) | A way to tie a channel, a room and the bot together. For when there is a dev log and a founders' room |
| Message effects on an ending | The effects' identifiers are not in Telegram's pages, and one that is wrong is refused. Not worth a guess |
| Polls, checklists, gifts, the TON wallet, business accounts, bots that make bots, paid posts, stories, join requests | Not this game's |

## Checked for breakage

| What changed | What it means here |
| --- | --- |
| `getMe` now answers with a fuller description of the bot (10.5) | Every field the game reads is there under the same name |
| Bots may see some messages of other bots in groups (10.0) | The game already drops every message a bot wrote: no bot is ever taken for a player |
| Mini Apps may not be used from another address than their own (10.2) | The game's page inside Telegram loads nothing of Telegram's and reads only the signed address it is opened with, so nothing changes |
| The kinds of update a bot may ask for grew (widget queries, guest messages, a stopped draft) | The game asks for exactly the five kinds it uses, on every poll. None of the new ones is sent to it |
