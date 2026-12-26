# The brand: where Paracosm stands, how it speaks, how it looks

Everything here was chosen by the owner, on a board of drawn options, in three reviews on
15 December 2026. What was turned down is not kept. A change to any of it is the owner's
to make.

The words are in the game: every line a player reads is in one file,
`engine/strings/en.toml`, and the app and the site are sent their words from it. The
look is being built in pieces; the table under "The look" says which are in the game.
`engine/tests/test_words.py` holds the game to what is
written here: the promise, the words never used, who speaks in the first person, and
that every line listed under "Lines to steer by" is really said somewhere.

## The promise

> **Many endings. Find yours.**

It stands under the name wherever one line is wanted: the store's subtitle, the bot's
description, the head of the site.

The sentence behind it, for wherever there is room for one: **what you choose, and how
your luck runs, decides which ending you find.**

"Many" is said of the game. Of one story the game says only what is true of it: each
story on the shelf has two or three endings, so the shelf says "more than one ending",
and it says even that only while every story on it has. A story that ends one way (a
world of a player's own whose plan could not be written) is promised nothing. When a
story ends, the line under it says how many endings it has and how many of them this
player has now found: that is the promise, kept in front of them.

Why these words and not the first draft ("Real dice. Real endings."): that line only
lands with someone who has been burned by a story that never ended, and it names a
mechanism where it should name what the mechanism gives you. The reader is assumed to be
new to this kind of game. Two things draw a newcomer: there are several endings to
discover, and the story is truly open, because luck has a say. The dice are still real,
still rolled where a player can see them, and still said to be. They are the proof, not
the promise.

## Where it stands

Read on 15 December 2026 from the competitors' own pages: their titles, their
descriptions, and the first lines a search shows of them. Not every page was read to the
end.

| Who | What it says of itself | Where |
| --- | --- | --- |
| AI Dungeon | "A text-based adventure-story game you direct (and star in) while the AI brings it to life." Its forum: "the infinite text-based adventure game" | aidungeon.com, reddit.com/r/AIDungeon |
| Voyage | "an AI-native RPG platform where persistent worlds remember your choices, relationships, and consequences across every adventure" | voyage.io |
| Friends & Fables | "DnD inspired text RPG powered by AI", "The Ultimate AI RPG Platform" | fables.gg |
| AI Realm | "The ultimate AI-powered RPG inspired by D&D 5e." | airealm.com |
| Dungeons Deep | "Every choice changes what happens next." | dungeonsdeep.ai |
| StoryRoll | "Play D&D, Sci-Fi, Fairy Tale, or Anime adventures with an AI Game Master." | storyroll.app |
| AI Game Master | "an AI text RPG that is based on your imagination and has no limits to your creativity, and storytelling" | its Google Play page |
| Neverend | "an AI-powered DnD-style roleplay game where every adventure is uniquely generated, every choice changes the story" | its App Store page |
| Everweave | "FREEDOM TO PLAY YOUR WAY." | everweave.ai |
| Hidden Door | "Pick a door. Step inside." | hiddendoor.co |

Three ideas, repeated: an AI, a famous tabletop game, and no limits. Two games on the same
shelf of the store are named for never ending (Neverend, Endless Fantasy AI).

What their players say back, in the forums where these games are played:

- "The AI basically never wants to end. It's built to keep the story going" (r/AIDungeon,
  "How to end a story?")
- "so they go on forever essentially. If I end up with a boring storyline I'll just drop
  it" (r/AIDungeon, "When do you usually 'end' an adventure?")
- "a digital setup for solo play that doesn't feel like just chatting with a yes-man AI"
  (r/Solo_Roleplaying)
- "AI is at best a yes man and at worst a corporate stooge." (r/rpg)
- "this bot has little to no memory of what you've already established" (148apps, a
  review of AI Dungeon)
- "My family would like to play some D&D but we are hopeless noobs and don't know anyone
  who plays." (r/DungeonsAndDragons, "Best AI Dungeon Master?")

**The corner nobody is standing in,** all of it already built:

| | What it means | The proof in the game |
| --- | --- | --- |
| It ends | A first story in about ten minutes. Every story has a last page, and more than one way to reach it | Chapters, a finale, two or three endings chosen by what the player did, a passport of the endings found |
| It plays fair | It can say no, and it does. Luck is real | Dice thrown where the player can see them, the chance said before a choice is made, every roll kept (`ROLLS`) |
| It has a host | A Game Master with a voice of their own, glad you came | The voice below |
| It needs no rulebook | Nobody has to have played anything before | The chance in plain words on every choice. No notation anywhere |

**Who it is for.** The ones who made up worlds as children. The ones who miss a table
they no longer have. And the ones who, in their own words, are "hopeless noobs" who never
had one. It is not pitched as that tabletop game with an AI in it: everyone else already
stands there, and it leaves the third group at the door.

**One thing to steer round.** Hidden Door leads with "Pick a door. Step inside." The mark
is an arch of light, which is its own drawing, and stays. In everything written, a story
is a story and never a door, and "step inside" is never set beside doors. The button
that opens a scene to step into carried a door for its sign; it carries a view now (🌄).

## Who speaks where

There are five voices, and each has its place. Mixing them is the thing to avoid.

| Voice | What it is | Where it speaks |
| --- | --- | --- |
| **The scene** | Two lines that have already started a story. "The ferryman said three coins. You have two." That one is the game's own. Each story on the shelf has two lines of its own (`hook`, in its file) | The game's own: at the head of the site and of the app's first screen, where nothing follows them but the game. A story's own: with that story, under its name, on its card on the app's shelf and on a card a friend passed on. **Not at the head of the shelf any more** (20 Dec): there, in a chat's first message and on the app's Shelf tab, they stood above the host with nothing to say whose they were, and in the private test they "came out of nowhere" (test log 6, 20). Not on the App Store page |
| **The Game Master** | The host. First person, glad you came | Everything outside a story that is not law or money: the welcome, the shelf, hints, waits, faults, the line after an ending, help. And the whole App Store page |
| **The word** | *n. a richly detailed imaginary world.* | Under the name, wherever the name stands by itself |
| **Plain** | Said once, clearly, with nobody in character | Prices, plans, limits, refunds, terms, privacy, the line that says an AI writes the story, the age line, anything about safety |
| **The maker** | The person who makes the game, as themselves | The dev log, notes to players, answers from the desk. Never the Game Master's voice |

Inside a story the narrator's own rules hold (`engine/prompts/narrator.md`): second
person, present tense, short.

## The Game Master

This is the voice the owner wrote for the classic edition (`hermes/SOUL.md`), brought from
the back room to the front door: "warm, wry, omniscient, endlessly inventive", "dry, kind,
a little theatrical", someone who has "run ten thousand worlds" and is "delighted,
genuinely, that this player has sat down".

| The Game Master is | And is not |
| --- | --- |
| A host. Speaks as "I", to "you" | A product. Never "we", never "our users", never "the app" |
| Glad you came, and shows it in the first breath | Gushing, or selling |
| Wry. The joke is on the world, or on the Game Master | Snarky. Never at the player's cost |
| A little theatrical: one flourish, then the useful thing | A performance. Never two sentences of charm before the point |
| Exact about fairness: "I do not fudge" | Vague about rules, or soft about a failure |
| Brief. One aside to a screen | Chatty |
| Fond of the old forms: "What do you do?", and something of its own in the dark | Pastiche. Seasoning, never the meal |
| Honest that it is an AI, once, early, in plain words | Coy about it, or forever apologising for it |

**Lines to steer by** (each is in the game, word for word, and a test holds it there):

- "There you are. I kept a light on."
- "Welcome in. I'm the Game Master: an AI, which you should know."
- "you say what you do, the dice have their say when it is risky, and we both find out how it ends."
- "Tap one. Or tell me what you'd rather do. The menu is a courtesy, never a cage."
- "I do not fudge."
- "I have dropped the dice. Nothing is lost: tap Try again, and any roll you made still stands."
- "Well played. Another?"
- "Nothing is on my shelf yet. I am still unpacking."
- "Some things stay off my table."
- "There are loose endings about, and one of them looks satisfied."

**What is in the dark.** The old text adventures kept a creature in the dark, and the
classic edition's Game Master borrowed theirs. Paracosm's own is made of its promise. An
ending is something a hero finds: "Many endings. Find yours." In the dark, with no light,
there are loose endings about, and one of them may find the hero first. It is said in two
places. In a story, as one dry line when a hero is in the dark without a light: an aside,
never explained, and nothing comes of it (`engine/prompts/narrator.md`). And in one of
the lines the Game Master answers with when someone tries to talk it out of the game.
The owner chose it on 26 December 2026 (Review 12), in place of the grue, which is
another game's.

It is said once in a story. Asked for a scene in a dark cellar, the real narrators made
the remark readily: the everyday one in about a third of such scenes, the premium one in
eight or more of ten ("No lamp burns here. Loose endings about, then."). So a story
notes that it has been said, and from then on its narrator is given its instructions
without the saying: asked again after that, neither made it once in seventy scenes.

How it is worded matters more than it looks. Told the reason for the line, the premium
narrator said the reason in a scene ("in this game an ending is something the hero
finds"). So the instruction calls it a figure of speech and says to leave it
unexplained, and that the scene is otherwise as it would have been, its choices
included. On that wording the everyday narrator returned a scene with no choices as
often as it does on the old instructions (11 times in 60, against 9 in 60 asked at the
same moment), and the premium one never did in 20.

**Words it never uses:** AI-powered, immersive, unleash, limitless, infinite, endless,
journey, experience (as a noun for the game), content, users, epic, ultimate.
("Epic" stands in the game once, as the name of a length of story: a saga in five arcs.
It is never used as praise.)

**Words it uses:** story (never session or chat), world, hero, the dice, the table, turn,
ending, the shelf, the passport, a plan (for what is paid for).

### How it sounds, by where it is

| Where | How | Like this |
| --- | --- | --- |
| The first message | The host: that it is an AI, how the game is played, what is on the shelf, the question. Then the age line, plain. Nothing stands above the host: two lines of a story did until 20 Dec, with nothing to say whose they were, and in the private test they "came out of nowhere" | "Welcome in. I'm the Game Master: an AI, which you should know." |
| A story's own two lines | With that story, under its name: on its card on the shelf, and on the card a friend passes on. The game's own two ("The ferryman said three coins. You have two.") open the front page, where nothing follows them but the game | "Every door in the house has locked itself. Every clock agrees that it is almost midnight." |
| Someone who has played before | One line | "There you are. I kept a light on." Still at the shelf after an ending: "Another, then." |
| The App Store page | The host throughout. Opens on a greeting, closes on an invitation | "Evening. I'm your Game Master." … "Pull up a chair." |
| A hint | One line, the host's, and only in a first story | "The menu is a courtesy, never a cage." |
| A wait | A stage direction, the one place the host is spoken of | "The Game Master is writing…" |
| A fault | The host owns it, says what was kept, says what to do | "I have dropped the dice. Nothing is lost: tap Try again, and any roll you made still stands." |
| After an ending | One line, warm, and what there is to come back for | "Well played. That is one of this story's three endings." |
| A model that declines a scene | The host, and no joke | "I am closing the book on that thread and turning the page." |
| A refusal at a hard line | Plain. No character, no joke | "That is a line this game does not cross at any rating" |
| Money | Plain | "Plans renew every 30 days until you stop them" |
| A crisis | A person's words, written by a person, never generated | (`safety.crisis` in the catalogue) |

Two things the drawn examples had that the game does not say, and why. "Tonight" ("six
stories are ready tonight"): a chat does not know what time it is where the player is,
and "tonight" at nine in the morning reads as a mistake. The store page keeps its
"Evening", which is a page and not a conversation. And "several endings" became "more
than one", for the reason under the promise.

## The look

| | Chosen | Review |
| --- | --- | --- |
| The idea | A doorway into each world: the game is the threshold, and the world is the star | Brand answers |
| The mark | B, "Passage": three arches of light, one inside another | 1 |
| The name | Narrow capitals (Bricolage Grotesque, width 78, weight 700) | 1 |
| Colour | The app wears the story. By itself it is quiet (ink and lamplight); inside a story it takes that story's colours, checked for contrast | 1 |
| Type | A book face (Newsreader) for what the Game Master tells, a clean face (Instrument Sans) for everything tapped | 2 |
| The Game Master's face | The lantern: no person, the light that goes ahead of you | 2 |
| Pictures | Five hand-made house styles: gouache, linocut, ink and wash, two-colour print, pulp cover. Each story has one. (Review 9, 24 Dec: all five in full colour, drawn clearly, each picture drawn at the shape of its frame and with a bleed) | 2 |
| The starter stories | The three rendered openings (The Glass Ledger, The Bridge at Karrow Ford, Six Lights Below) are redrawn | 2 |
| Faces | The people you meet, each in an arch, drawn when a scene first names them. The hero's face is shown: where you choose who to play, on the sheet, on the ending. Players pick an emblem, never a photograph | 2 |
| Screens | As drawn on the board: a story in play, the shelf, the passport as the endings you have found, an ending | 2 |
| Icons | Drawn, in the app only. A chat keeps emoji, from one fixed list: one for each kind of thing a hero does, never one a narrator made up, and never the sparkle | 2 |

Rules the look holds to: one shape; the world is the star and the app stays quiet round
it; nothing that names or imitates another work; every face drawn, never a photograph and
never a real person; text readable on every story's colours; movement stops when the
phone asks for less.

### What of it is in the game

| Part | State |
| --- | --- |
| The mark and the name | **In the app and the site** (15 Dec): the app's icon, the page's icon, the top of the front page and the shelf. The name is drawn from the face's own outlines, so no file of that face is carried |
| The quiet look | **In the app and the site**: ink (`#12141B`), lamplight (`#F6DFA8`) for what can be tapped and for the move that is yours |
| Type | **In the app and the site**: scenes and everything the Game Master says in the book face, everything tapped in the clean face. Both faces ship with the app (`app/THIRD-PARTY-NOTICES.md`) |
| The lantern | **In the app and the site**: beside the Game Master's welcome and its asides |
| Drawn icons | **In the app and the site** for its places, the goal, the hero, the clock, the roll, the game's own buttons and every choice in a story. The app shows no emoji |
| A card's heading | **In the app and the site**: where a chat leads a line with an emoji, the app sets a heading and leaves the emoji to the chat |
| A story's own colours | **In the game** (15 Dec). The story screen and its table wear them, with the bar under them; the shelf, the passport and everything else stay quiet. Three of the six starter stories are as drawn on the board (The Glass Ledger, The Road to Saffron Gate, The Silent Bell); the other three were set by hand in the same manner and have not been before the owner: Karrow Ford in moss and torchlight, Six Lights Below in the deep and a lamp's cold light, Wither Hollow in soot and faded rose. Every set is checked for words that can be read (4.5 to 1), and a set that fails is left for the quiet look |
| A described story's colours | **In the game**, and not as first planned. The plan was to take them from the story's picture. The game installs nothing on the server it runs on, and reading a picture's pixels needs a library it does not have. So the opening's writer chooses two words, where the story happens (ink, violet, sea, forest, earth, wine, snow, sand, mist) and the one light in it (gold, amber, rose, red, teal, cyan, green, violet), and the set is built from those: 72 sets, each checked |
| A choice's kind, from a fixed list | **In the game** (15 Dec): twenty kinds, named by the narrator. The app draws each; a chat shows one fixed emoji for each (`docs/design/STORY-STRUCTURE.md`) |
| The passport, as drawn | **In the app and the site** (15 Dec): each ending found in the arch of its story, with the story's picture or, where it has none, its own colours; the ones not found yet as empty arches that begin the story again; what was kept. It says "Every ending you have found", not "every door": a story is never called a door |
| The ending, as drawn | **In the app and the site** (15 Dec): the story's picture in one wide arch (its own colours where it has no picture), the ending's name, a small arch for each ending the story has with the ones found lit, and beside them the count and how the dice went. Going on with the story is the one lamplight button, stepping inside and the chronicle sit side by side, how it went for the player is one row of three, and telling another story is a line under them. The Game Master's line that says the count in words stays in a chat, which has no arches to draw, and is left out here so that the count is said once |
| Choosing a hero, as drawn | **In the app and the site** (16 Dec): a story from the shelf asks "Who will you be?" before it begins, in the story's own colours, with each ready hero's face in an arch, who they are and the one thing they do best. The first is chosen already, so a story is two taps away. **"Describe someone of your own" is built** (23 Dec; the owner brought it forward on 16 Dec): a line under the faces opens a box, a sentence written there becomes a hero who stands last, marked "Yours", and is the one chosen. Where their plan draws faces their face is drawn as they are made, and arrives in their arch a few seconds later; a free player's stands in the plain arch (`docs/design/STORY-STRUCTURE.md`, "A hero of your own"). **In a chat a first story still begins in one tap, as the first hero**, so that nothing stands between a stranger and their first scene; from the second story on a chat asks too |
| The hero's face | **In the game** (16 Dec) for the starter stories: all thirty-six ready heroes of the first six, and the twelve of the two added on 23 Dec, drawn once in their story's house style and shipped with it. Shown where a hero is chosen and on the hero's sheet. Not on the ending, which stands under the story's picture. A hero of the player's own has theirs where their plan draws faces (24 Dec), in the plainest house style. A hero that a described story makes has no face shown yet |
| Faces of the people you meet | **In the app and the site** (16 Dec). The plan was to draw each starter story's cast once and ship it; but who is in a story is written into its hidden plan, which every installation writes for itself, so there is no one cast to draw here. The owner's answer: draw them on the machine that runs the game when its plans are written, so that free players see them too, with one setting to change it (`paracosm set faces.people plans`, or `off`). A plan now says how each of its people looks; an update draws the faces (18 cents for the six starter stories, drawn here); a face is shown under the scene that names its person and gathered on the Table tab, and never before. As drawn on the board, with two differences: someone is called by the name the scene gave them, never by a role before it (the game does not know that someone unnamed has walked in), and on a phone the Table's faces stand two abreast, not three. `docs/design/MEDIA.md` has the rest |
| The story's map | **In the app and the site** (23 Dec). The Table tab listed the places a story had been; the owner chose a drawn map, lit as you go (21 Dec). It is one picture of the story's places in the story's own house style, in a low arch, under a night that lifts where the story has been: a pool of light and a name for each place found, a ring round the one the story is in, a faint mark for each not yet reached, and how many are found. Its marks are in the story's accent, and in lamplight where the story is a sunlit one, whose accent would be lost on the dark. `docs/design/MEDIA.md` has where the picture comes from. Seen in a browser at a phone's size, and never on a phone |
| Players' emblems | Not built: put off until after launch by the owner on 16 Dec (`docs/launch/COMMUNITY.md`) |
| The five house styles | **In the game** (15 Dec), **in full colour since 24 Dec**: gouache, colour woodcut, ink and watercolour, screen print, pulp adventure. The first five were gouache, linocut, ink and wash, two-colour print and pulp cover; after a first play-through the owner found the two-colour ones "so stylized, it hinders being able to see the detail of the actual scene", and chose full colour for all five from the same scenes drawn both ways. Each is one sentence that leads every picture's prompt, word for word, with the story's own colours and light after it. Each starter story names one, and between them the six use all five; a described story's is chosen by its opening's writer (`docs/design/MEDIA.md`). Drawn once for real in each: a scene and a face for all six stories |
| The three openings redrawn | **In the game** (15 Dec): The Glass Ledger, The Bridge at Karrow Ford and Six Lights Below open on the pictures chosen on the board, with their paper margins trimmed so that they fill an arch or a card to its edge |
| The bot's picture, and its description and About line set by one command | **Built** (15 Dec): `paracosm look` shows the maker the picture (the mark) and both texts beside what the bot says today, asks once, and sets all three. Tested against a stand-in for Telegram, and never run against the real one from here |
| A scene under its picture, as drawn | **In the app and the site** (16 Dec). A story opens under its own picture in the one wide arch, with its name under it, as it ends: the board drew a scene so, and as first built a story opened on a page of words with its picture below the choices. A scene in the middle of a story stands under its picture too. That picture is drawn after the words and arrives some seconds later, so the owner chose, on 16 Dec, **"above, place kept"**: the scene shows a lower arch from the start, holding the story's own light, a shade off the page so that its shape is seen; the picture comes up in it when it comes, and nothing that is being read moves. The game says with each scene whether a picture of it is being made, and with each picture which scene it is of. A place still empty when the player moves on is given up as the page turns. An ending's own picture stays a card under it: an ending stands under the story's picture. In a chat nothing changes: a picture follows its scene as a message of its own |
| The store's screenshots and icon in the new look | **Both are** (16 Dec): eight screenshots from one real story, in the order a player comes to them (`docs/launch/iphone/LISTING.md`). The owner chose that order ("as a player meets them") and kept that set as the kit's draft, the same day. On 24 December, with every picture in the game in full colour, the owner chose to have them made again ("Yes, make them again"), and they were, from one real story the same day |

None of it has been seen on a phone: the pages were looked at in a browser at phone
size, and the iPhone build has not been made since the typefaces and the drawing package
(`react-native-svg`) were added.

## How sure this is, and what is open

| Part | How sure | Why |
| --- | --- | --- |
| The promise, and who speaks where | High | The owner's own choices, made on drawn examples |
| The Game Master's character | High | The owner's own text for the classic edition |
| What competitors say of themselves | Medium | Their own words, but read as titles, descriptions and search excerpts on one day. They change |
| What their players say | Low to medium | Six remarks from public forums. Enough to show the complaint exists, not how common it is |
| "Nobody leads with an ending" | Medium | True of the pages read. Not a search of every app in the store |

Open:

- **The name has still not been searched for** in the stores or a trademark register:
  doing so sends the project's name to an outside service. The owner's to do, or to ask
  for.
- **The store's keywords** were written for the first listing and have not been checked
  against what people search for.
- **Whether a talking host wears thin** over many stories is not known. The rule that
  holds it back (one aside to a screen, hints in a first story only) is a guess to test
  with the pilot.
- **The words have been read by nobody but their writer and the owner.** They are in the
  game and tested for what they must and must not say. Whether a stranger reads the
  first message and knows what to do is what the cold test is for.
- **The App Store page is a draft** in the host's voice (`docs/launch/iphone/LISTING.md`),
  for the owner to approve like every other public word.
