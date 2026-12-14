# The App Store listing

> **Draft for the owner's approval.** Every word here is yours to change. Nothing is
> posted by anyone but you: these are the words to paste into App Store Connect, field by
> field. They were written against Apple's App Review Guidelines as they read on
> 13 December 2026.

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
| Subtitle (30) | `A story game that plays fair` |
| Promotional text (170) | `Describe any world and play it. A Game Master writes your story, rolls real dice where you can see them, and brings every story to a real ending.` |
| Keywords (100, commas and no spaces) | `text adventure,interactive fiction,game master,rpg,story,dice,solo,tabletop,choices,roleplay,ai` |
| Primary category | Games. Subcategories: Role Playing, then Adventure |
| Price | Free |
| Availability | United States only, to begin with |
| Support URL | `<your address>/support` |
| Marketing URL | `<your address>/` |
| Privacy Policy URL | `<your address>/privacy` |
| Copyright | `2027 <the seller's name>` |
| What's New (first version) | `The first version.` |

The name has not been searched for in the App Store or in a trademark register: doing so
would have sent the project's name to outside services. Search both yourself before you
make the app's record, because a name cannot be reused once another app holds it.

## The description (4,000 characters; this is about 2,400)

```text
Paracosm is a Game Master in your pocket. Pick a world, or describe one of your own, and play it by tapping a choice or by saying what you do.

IT PLAYS FAIR
When your hero tries something risky, the game sets the difficulty before the dice are rolled, rolls a real twenty-sided die, and shows you the roll. Every roll of a story is kept in a log you can read. The story goes where the dice and your choices take it.

EVERY STORY HAS AN ENDING
Your goal, what is at stake and how much time is left stay at the top of the screen. A first story takes about ten minutes and ends properly, with an epilogue shaped by what you chose. Finished stories go in your passport, with one thing your hero kept from each.

ANY WORLD YOU CAN DESCRIBE
Start with one of six original worlds: a heist on the canals, a bridge to hold until dawn, a locked house where every clock is counting down, a silent bell in a mountain town, a race across a glass desert, a rescue on the sea floor. Or write a sentence or two about a world of your own, and the Game Master builds a new story in it, with its own plot and its own characters.

MADE FOR A PHONE
Short scenes. A picture for the moments that matter. Your map, your inventory and your quest log one tap away. Dice you can feel.

WHAT IS FREE, AND WHAT A PLAN ADDS
Free: complete short stories, two new ones a week; the Daily, a five-minute chapter that everyone plays on the same day; and one world of your own each week.

Resident and Worldbuilder are monthly plans. They continue any story past its first ending, open full-length stories and longer campaigns, and give more worlds of your own and more pictures. Worldbuilder adds a premium storyteller, scenes read aloud, and short animated scenes. Each plan's exact allowances are listed in the app before you buy. There is no "unlimited" and no hidden limit.

Plans renew each month until you cancel, which you can do at any time in your Apple account's subscriptions.

GOOD TO KNOW
- An AI writes the story and draws the pictures. It can get things wrong. You can report any scene from under the scene itself.
- What you write is sent to AI services so that they can write the next scene. The app names them and asks you before your first story. Your name and your account are not sent with it.
- Paracosm is for adults, 18 and over. Stories are PG-13 unless you ask for an R rating, and no story includes explicit sexual content.
- You can play without making an account, and you can delete everything from Settings.

Terms of use: <your address>/terms
Privacy: <your address>/privacy
```

Two sentences depend on what is switched on when you submit, because Apple checks that
whatever the listing says is on sale can be found in the app (2.1(b)):

- If the illustrated chronicle is on sale (`paracosm set sell.chronicle true`), add after
  the Worldbuilder sentence: `An illustrated chronicle of a finished story can be bought on its own.`
- If pictures are not on (`paracosm media` says "starter pictures only"), take out
  "A picture for the moments that matter.", "and more pictures", and the Worldbuilder
  sentence's "scenes read aloud, and short animated scenes".

## The pictures

Apple asks for at least one screenshot and takes up to ten. Six are in
[`screenshots/`](screenshots/), at the two sizes Apple names for current iPhones:
`large/` (1320 by 2868) and `medium/` (1206 by 2622). Upload the large set in this
order; Apple scales it for the other sizes. If it asks for the medium ones too, they are
the same six.

| Order | File | What it shows |
| --- | --- | --- |
| 1 | `1-story.jpg` | A story's first scene: the goal on top, the scene, the choices |
| 2 | `2-dice.jpg` | A roll: the picture, the die and what it beat, what happened |
| 3 | `3-worlds.jpg` | The worlds to choose from, each with its picture |
| 4 | `4-table.jpg` | The quest log, the map, the hero and what they carry |
| 5 | `5-ending.jpg` | An ending, its numbers, and what can follow it |
| 6 | `6-passport.jpg` | The passport: the ending found, and what the hero kept |

They are not mock-ups. They were taken on 14 December 2026 from the app's own screens,
during one real story played to its ending on the models and the picture service the
game uses, and set in a frame the size of the phone with the room an iPhone leaves at
the top and the bottom. `app/scripts/store-shots.sh` takes them again whenever the app's
look changes (one story, about twenty cents).

Apple's rule for them (2.3.8) is that they suit every age even though the app does not,
so the story in them is the mildest of the six, and none shows a weapon or a wound. None
shows a price (2.3.7), a real person's name (2.3.9), or any other place to play (2.3.10).

The app's icon is `app/assets/images/icon.png`, drawn by `app/scripts/icons.mjs`. The
build carries it; nothing is uploaded by hand.
