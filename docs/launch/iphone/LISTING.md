# The App Store listing

> **Draft for the owner's approval.** Every word here is yours to change. Nothing is
> posted by anyone but you: these are the words to paste into App Store Connect, field by
> field. They were written against Apple's App Review Guidelines as they read on
> 13 December 2026.

**Who is speaking.** The whole page is in the Game Master's voice, first person, as you
chose on 15 December 2026: it is the one place where the host speaks from the first line
to the last. It opens on a greeting and closes on an invitation. Money is still said
plainly: the host says so, and then says it without a joke. The line under the name is
the promise you chose, "Many endings. Find yours." ([the brand notes](../../design/BRAND.md)
have the rest.)

Three rules of Apple's shaped the words, and are worth keeping to if you rewrite them:

- **No other app, platform or property is named** (guidelines 2.3.7, 2.3.10, 5.2.1). Not
  Telegram, not another game, not a film or a book. The listing says a player can describe
  any world; it never gives an example that belongs to someone else.
- **No prices in the name, subtitle or pictures** (2.3.7). Prices are shown by the store
  itself, in each country's money.
- **What costs extra is said to cost extra** (2.3.2).

Where a line says `<your address>`, put the address your game is at, as in
`https://play.example.com`.

## The fields

| Field (and Apple's limit) | Paste this |
| --- | --- |
| Name (30 characters) | `Paracosm` |
| Subtitle (30) | `Many endings. Find yours.` |
| Promotional text (170) | `Evening. I'm your Game Master. Eight worlds are open tonight, and each story has more than one ending. You choose, the dice have their say, and we both find out.` |
| Keywords (100, commas and no spaces) | `text adventure,interactive fiction,game master,rpg,story,endings,dice,solo,tabletop,choices,ai` |
| Primary category | Games. Subcategories: Role Playing, then Adventure |
| Price | Free |
| Availability | United States only, to begin with |
| Support URL | `<your address>/support` |
| Marketing URL | `<your address>/` |
| Privacy Policy URL | `<your address>/privacy` |
| Copyright | `2027 <the seller's name>` |
| What's New (first version) | `The first version. Eight worlds are ready, and there is a chair for you.` |

The name has not been searched for in the App Store or in a trademark register: doing so
would have sent the project's name to outside services. Search both yourself before you
make the app's record, because a name cannot be reused once another app holds it.

## The description (4,000 characters; this is about 3,300)

```text
Evening. I'm your Game Master.

I have eight worlds open tonight, and room for any world you can describe. Sit down, tell me what you do, and I will tell you what happens.

MANY ENDINGS. FIND YOURS.
Every story on my shelf has more than one ending, and I do not know which is yours. What you choose, and how your luck runs, decides it. When a story ends I tell you how many endings it has and how many of them you have found. The others are still in there.

YOU CHOOSE. THE DICE HAVE THEIR SAY.
Before you take a risk I tell you your chance, in plain numbers, and what it could cost you. Then I roll a real twenty-sided die where you can see it. I set what you needed before it left my hand, I keep every roll in a log you can read, and I do not fudge. A near miss still works, at a price.

A WHOLE STORY IN TEN MINUTES
Your goal, what is at stake and how much time is left stay at the top of the screen, so you always know what you are doing and why. Your first story takes about ten minutes and ends properly. Each one you finish goes in your passport, with one thing your hero kept from it.

EIGHT WORLDS, OR ONE OF YOUR OWN
A door in a hedge that opens on another world. Three nights to save an inn, and two people worth losing your heart to. A heist on the canals. A bridge to hold until dawn. A locked house where every clock is counting down. A silent bell in a mountain town. A race across a desert of glass. A rescue on the sea floor. Or give me a sentence or two about a world of your own, and I will build a story in it, with its own plot and its own people.

YOU NEED NO RULEBOOK
If you have never played anything like this, good. Tap a choice, or tell me in your own words what you would rather do. The menu is a courtesy, never a cage.

MADE FOR A PHONE
Short scenes. A picture for the moments that matter. Your map, what you carry and your quest log one tap away. Dice you can feel.

WHAT IS FREE, AND WHAT A PLAN ADDS
I will be plain about money. Free: complete short stories, two new ones a week; the Daily, a five-minute chapter that everyone plays on the same day; and one world of your own each week.

Resident and Worldbuilder are monthly plans. They continue any story past its first ending, open full-length stories and longer campaigns, and give you more worlds of your own and more pictures. Worldbuilder adds a premium storyteller, scenes read aloud, and short animated scenes. Each plan's exact allowances are listed in the app before you buy. There is no "unlimited" and no hidden limit.

Plans renew each month until you cancel, which you can do at any time in your Apple account's subscriptions.

WHAT YOU SHOULD KNOW ABOUT ME
- I am an AI. I write the story and draw the pictures, and I can get things wrong. You can report any scene from under the scene itself.
- What you write is sent to AI services so that the next scene can be written. The app names them and asks you before your first story. Your name and your account are not sent with it.
- My table is for adults, 18 and over. Stories are PG-13 unless you ask for an R rating, and no story includes explicit sexual content.
- You can play without making an account, and you can delete everything from Settings.

Your first story takes about ten minutes. Pull up a chair.

Terms of use: <your address>/terms
Privacy: <your address>/privacy
```

Two sentences depend on what is switched on when you submit, because Apple checks that
whatever the listing says is on sale can be found in the app (2.1(b)):

- If the illustrated chronicle is on sale (`paracosm set sell.chronicle true`), add after
  the Worldbuilder sentence: `I can also make an illustrated chronicle of a finished story, which is bought on its own.`
- If pictures are not on (`paracosm media` says "starter pictures only"), take out
  "A picture for the moments that matter.", "and more pictures", "and draw the pictures",
  and the Worldbuilder sentence's "scenes read aloud, and short animated scenes".

And three sentences are promises the game keeps in code, to check before you change
them: "more than one ending" is true of every story on the shelf (the game itself stops
saying so if one has a single ending); "how many of them you have found" is said under
every ending of a story from the shelf; and "your chance, in plain numbers, and what it
could cost you" is on every choice that is rolled for.

## The pictures

Apple asks for at least one screenshot and takes up to ten. Eight are in
[`screenshots/`](screenshots/), at the two sizes Apple names for current iPhones:
`large/` (1320 by 2868) and `medium/` (1206 by 2622). Upload the large set in this
order; Apple scales it for the other sizes. If it asks for the medium ones too, they are
the same eight. A search in the App Store shows the first three side by side.

| Order | File | What it shows |
| --- | --- | --- |
| 1 | `1-worlds.jpg` | The shelf: the name, the Game Master's greeting, and the first of the stories with its picture |
| 2 | `2-who.jpg` | "Who will you be?": six people to play, each with a face |
| 3 | `3-story.jpg` | A story opening: its picture in the arch, its name, the first scene, who is played, and the goal |
| 4 | `4-roll.jpg` | A roll: the chance it had, what the die showed, what came of it. Then the next choices, each with its chance and what it risks |
| 5 | `5-met.jpg` | A scene that puts a decision: the three people met so far, with their faces, and the two ways to answer |
| 6 | `6-table.jpg` | The table: the hero, and the four people the story introduced |
| 7 | `7-ending.jpg` | An ending, under the story's picture |
| 8 | `8-passport.jpg` | The passport: the ending found, the two still to find, and what the hero kept |

They are numbered in the order a player comes to them. That is the order you chose on
16 December 2026 ("as a player meets them"), so the three a search shows are the shelf,
who to play, and a story opening. You chose the same day to keep that day's set as the
kit's draft, and on 24 December, once every picture in the game was in full colour, to
have the set made again. The order is still yours to change: the numbers in the files'
names are the only place it is kept.

They are not mock-ups. They were taken on 24 December 2026 from the app's own screens,
with one real story played to its ending on the models and the picture service the game
uses, and set in a frame the size of the phone with the room an iPhone leaves at the top
and the bottom, in the colour the app was wearing. Two were chosen from what the story
happened to hold: the roll is the best of its rolls (one that worked), and the table is
as it stood at the end, with everyone met. The fifth is caught as a phone shows a scene
part-way down: its first line stands half under the goal.

`app/scripts/store-shots.sh` takes all eight again whenever the app's look changes: one
story, about 45 cents. With `SHOTS_UNTIL=story` it takes only the first three, which
cost nothing.

A scene in the middle of a story stands under its own picture, where the game draws it
one (you chose "above, place kept" on 16 December). In this story the scene with the best
roll was not one of those, so the fourth shows a roll over words alone. The script waits
for a scene's picture before it takes a moment inside a story, and shows the roll under
it when there is one. `SHOTS_DRY=1` tries the script itself on stand-in models and
pictures, for nothing, and writes somewhere other than the kit. On a machine whose
starter-content line is spent, `SHOTS_LINE=reserve` books the story to another line.

Apple's rule for them (2.3.8) is that they suit every age even though the app does not,
so the story in them is among the mildest of the eight, and no picture in them shows a weapon or
a wound. (The hero's sheet gives her health as a number, 5 of 9.) None shows a
price (2.3.7), a real person's name (2.3.9), or any other place to play (2.3.10).

The app's icon is `app/assets/images/icon.png`, drawn by `app/scripts/icons.mjs`. The
build carries it; nothing is uploaded by hand.
