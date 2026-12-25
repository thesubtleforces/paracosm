# Pictures, clips and voice

How the game shows and speaks, what each piece costs, and what was found when it was tried
for real on 12 Dec 2026. The code is `engine/src/paracosm/media/`; the prices are in
`engine/config/media.toml`.

## The rule

**Media is a chaser.** The scene and its choices are on screen first. Whatever is made for
that scene arrives a moment later as a message of its own, and a scene the story has
already left gets nothing. No way of going wrong can slow a turn or fail one: every
failure ends with the game as it was, in words.

## What is made, by what, for how much

Everything is made by fal.ai, through its queue, with one key (`FAL_KEY`). Each endpoint
was called for real once and its exchange kept as a test fixture
(`engine/tests/fixtures/fal`).

| Piece | Made by | Cost | Seen on 12 Dec |
| --- | --- | --- | --- |
| Turn art | FLUX 3 Klein, 896×672 | $0.008 | 1 to 2 seconds |
| The same people in a new scene | Klein Edit, from the faces of those the picture names: the hero's and up to two more | $0.009 | 2 to 4 seconds |
| A hero's portrait (never shown) | FLUX 3 Klein, 768×768. Only for a hero with no face already: a story's ready hero is drawn from the face the player chose them by | $0.008, once a day per story | 2 seconds |
| The face of someone a hero meets | FLUX 3 Klein, 768×768 | $0.008, once | 2 seconds (16 Dec) |
| The face of a hero a player made of a sentence | FLUX 3 Klein, 768×768 | $0.008, once a hero, counted when it is theirs | 2 to 3 seconds (24 Dec) |
| A story's map | FLUX 3 Klein, 768×768 | $0.008, once | 2 seconds (23 Dec) |
| Key art | FLUX 3 | $0.048 | 5 to 10 seconds. It chooses its own size |
| An ending clip, 5 seconds with sound | H3 Max Turbo, from the ending's picture | $0.20 | 7 seconds |
| A scene read aloud | xAI TTS, an MP3 | $0.015 per 1,000 characters, about a cent a scene | 2 seconds |

The vendor is told to delete each file after a day. Most pictures go from the vendor's
address straight to the player and are let go with it. The game keeps a few for itself:
the pictures a story opens and ends on and a chronicle's, for the app; a hero's portrait;
the faces of the people a hero meets; and a story's map (both below).

## Who gets what

| | Visitor | Resident | Worldbuilder | Architect |
| --- | --- | --- | --- | --- |
| A starter world's own opening picture | Yes | Yes | Yes | Yes |
| A title picture for a world they describe | Yes | Yes | Yes | Yes |
| The faces of the people met in a starter story, where the machine has drawn them | Yes | Yes | Yes | Yes |
| The faces of the people met in a story they describe | | | Out of the 120 | Out of the 140 |
| The face of a hero of their own (`/hero`), drawn when the hero is made, or when a story is next begun as one who has none | | | Out of the 120 | Out of the 140 |
| A starter story's map, where the machine has drawn it | Yes | Yes | Yes | Yes |
| The map of a story they describe | | Out of the 120 | Out of the 120 | Out of the 140 |
| Turn art | | 120 a month | 120, hero kept recognisable | 140, hero kept recognisable |
| Key art at openings and endings | | | | 10 |
| An ending clip | | | 3 | 10 |
| Scenes read aloud, when asked for | | | 30 | 70 |

At a table of several the pictures count against the host's plan. The player sets the
pace: `ooc: more pictures`, `fewer pictures`, `no pictures`, and `ooc: voice on` or
`voice off`. What they ask for holds for their next story too.

At the normal pace a picture is due at an opening, when a chapter closes, at an ending, and
otherwise every third scene. A full-length story is about ten pictures, so 120 a month is
about a dozen stories.

A scene that is due a picture says so as it is told (`pictured`), and the picture says
which scene it is of (`of`). In a chat neither is needed: the picture follows its scene as
a message of its own. The app sets the picture over its scene, in an arch that is there
from the moment the scene is, so that the words under it do not move when the picture
comes some seconds later (`docs/design/APP.md`, "A scene under its picture"). A picture is
shown only while its scene is still the one on screen. One made after the player has
moved on is paid for and never shown, as before; the app gives up the place it kept.

## The starter worlds' own pictures

A stranger's first scene should have a picture, and showing it should cost nothing however
many strangers there are. So each starter world's opening picture was made once
(`paracosm worlds art`, key-art quality, $0.29 for the first six and 10 cents for the two
added on 23 Dec) and ships with the world (`engine/worlds/<id>/opening.jpg`, 2.2 MB in all). The game hands the file to Telegram the
first time it is needed and uses Telegram's own file id ever after. A game with no key at
all still opens every starter story with its picture.

So is the face of each of a starter world's ready heroes (`hero-1.jpg` to `hero-6.jpg`
beside it, 2.8 MB for the forty-eight, a cent each): the app shows them where a player
chooses who to play, and on the hero's sheet. `paracosm worlds art` makes whatever
picture a world has not got yet; `--faces` or `--openings` names one kind, and `--force`
makes them again. A face is asked for from the hero's look in the world's file, in the
story's house style.

What drawing the thirty-six showed (16 Dec, 58 cents with the redrawing):

- **A look that names boots or a belt gets the whole figure drawn, small.** Two of the
  first thirty-six came back full length, and one of them, "a small, unhurried woman",
  looked like a child. Everyone in the game is an adult. A face is now asked for as "a
  close portrait of an adult, head and shoulders only, the face filling most of the
  frame", with "nothing below the chest is in the picture" after the look. All
  thirty-six were drawn again that way, and all came back close and adult.
- **A hand-made style draws its own margins.** A paperback's edge, a torn sheet of
  paper: cut to an arch they showed as bands down the sides. A face is trimmed by 8% on
  each side before it is kept.
- **A limited palette can paint a face in it.** One man came back turquoise, in the
  story's own two colours. He was drawn once more. Nothing in the code prevents it:
  whoever draws faces again should look at them.
- **A look needs its period.** "A young officer" and "an oversized helmet" came back in
  a peaked cap and a steel helmet, in a story with swords. Those two looks now say
  "captain … over mail" and "iron helm".

What the private test showed, and the third drawing (20 Dec, 39 cents):

- **"The face filling most of the frame" cut heads off.** An arch is narrowest at its
  top, and a face that fills its picture has its crown in the part the arch takes away:
  on the tester's phone, heads were cut by the arch. Two things changed. A face is now
  asked for as "a bust portrait of an adult, from the chest up, seen from the front and
  centred. The figure is small in the frame: the head takes up about a third of the
  picture's height, with a wide band of plain background above the hair and at both
  sides" (softer wordings were tried first, and still left two heads in three at the
  top edge). And the app hangs a face from the top of its arch (`face` on `Arch`,
  `hung()` in `src/components/arch.tsx`): the picture is made as wide as the arch is
  tall, and its top sits at the arch's own, so the band of background is what the
  round of the arch cuts, and the head is under it.
- **The trim comes off the sides and the foot, never the top.** The margins a hand-made
  style draws are still trimmed, but for a face the top keeps everything and the foot
  loses twice (`keep_top` in `tools/starterart.py`), so the picture stays square and the
  room above the head stays.
- **"Young", "small" and "too big for him" draw a child.** Four heroes came back looking
  under age with the wider framing. Their looks now state an age in the twenties ("a
  slight, quick woman of twenty-five"), and those four were drawn again. All thirty-six
  were then looked at as the app hangs them, one by one.

What drawing the two new stories' pictures showed (23 Dec, 24 cents with the redrawing):

- **Both openings were right at the first asking.** One came back with the paper's edge
  round it, which was trimmed away so that it fills an arch to its edge, as the three
  redrawn on the board were.
- **Six of the twelve faces were drawn again.** Two were of people whose names say where
  their families are from, and whose looks did not: the picture model drew what it draws
  when it is told nothing. A look now says it, in what is seen (skin, hair). One came back
  closer than it was asked for, with its hair at the arch's curve. One, of a woman of
  twenty-six, did not look plainly adult, and is now thirty. And a backpack "covered in
  badges" came back with marks on the badges that read as lettering, twice, until the
  badges were taken out of the look.

## The faces of the people a hero meets

The app shows the face of someone a story has introduced: in a line under the scene that
named them ("You have met"), and gathered on the Table tab with who they are and where
they were met. The owner asked for this on the look's board, and on 16 Dec chose where
the faces come from: **drawn on the machine that runs the game, with one setting to
change it.**

**Why not drawn once and shipped, as the heroes' faces are.** Who is in a story is
written into its hidden plan, and every installation writes its own plans. There is no
one cast to draw here: the people of The Silent Bell on one machine are not those on
another.

**So a plan says how each of its people looks, and the machine draws them.**

- A plan's writer gives each person a `look`: one phrase that begins "a" or "an", with
  about how old they are, their build, hair and dress, and one thing that marks them out.
  Only what a first meeting shows: no name, nothing they want, nothing they hide. The
  narrator is given the same words, so a scene that shows someone and the face beside it
  are of the same person. Plans written before this have no looks: `PLAN_VERSION` is 3,
  and an update writes the starter stories' plans again (about 70 cents with the top
  writer, measured here on 16 Dec).
- After it has written the plans, an update draws the faces that are missing
  (`media/faces.py`, `tools/starterart.py`): 23 faces for the six starter stories here,
  18 cents. It needs the picture key; on a machine without one nothing is drawn, and
  `paracosm media on` draws them when the key arrives. `paracosm worlds art --people`
  draws whatever is missing, and with `--force` all of them again.
- A face is kept in the data folder beside the plan (`worlds/<story>/faces/`), as the
  vendor made it. It is named from the words it was drawn from (the style and the look),
  so a plan written again finds the faces it still has, and a story still being played on
  the older plan keeps its own.
- **A face is only ever shown once a scene has named its person.** The game sends its
  address (`/v1/face/<story>/<name>.jpg`) to nobody whose story has not introduced them.
  Nobody who has not been sent the address can work it out, so it is fetched without a
  sign-in and may be kept by any cache. A picture must not give a stranger away.
- In a story a player describes there is no plan until that story is begun, so a face is
  drawn the first time its person is met, for a plan that keeps characters recognisable.
  It counts as one of the plan's pictures and is kept beside that story, for that
  player alone (`/v1/kept/`).
- A scene's own picture is told how those already met look, in the name's place: whoever
  stands in a scene's picture is who their face shows.

**The setting** is one command, and takes effect when the game restarts:

| To have | Run | What it means |
| --- | --- | --- |
| Faces for everyone (as shipped) | `paracosm set faces.people everyone` | Faces drawn on this machine are shown to whoever plays. In a described story they are drawn as met, on a plan that keeps characters recognisable |
| Faces for plans that keep characters recognisable | `paracosm set faces.people plans` | Nobody else is shown a face. An update draws none; each is drawn as its person is met, as one of the plan's pictures (a face already on the machine is used, not drawn again) |
| No faces | `paracosm set faces.people off` | None are drawn, shown or handed over. The people a story has met are still gathered, by name |

A table of several plays on its host's plan, here as everywhere.

What drawing the first 23 showed (16 Dec, 25 cents with the redrawing):

- **The writer's looks were what was asked for.** All 23 began "a" or "an", gave an age,
  a build, hair, dress and one mark, in 16 to 21 words, and named nobody.
- **Two of the 23 are children**, as their stories have them (a boy of twelve, a girl of
  about twelve). So someone a hero meets is not asked for as "an adult", as a hero is:
  their look says how old they are.
- **A palette taken at its word paints skin in it.** In the gouache story of gold and
  turquoise, one woman came back turquoise and another tinted. The three styles that
  painted in full colour (gouache, ink and wash, pulp cover) ended a face's prompt with
  "Natural skin tones." All four were drawn again and came back with skin of their own
  colour. The two styles that printed in two inks drew a face in their inks. (Since 24
  December every style is in full colour, and every face's prompt ends so.)
- **A look needs its period, here too.** "A kettle helm" came back as a hard hat, "a
  red-lacquered breastplate" as a sleeveless top, and "a youth of seventeen" as a child
  of ten. The plan's writer is now told that whoever draws from a look knows nothing of
  the story: say what a thing is made of and of what kind it is, and call anyone of
  sixteen or more a man or a woman, with their age. That story's plan was written again
  and its four people drawn: "an iron kettle-helm", "a dented steel breastplate" and "a
  gangly young man of seventeen" came back as those things.
- **A hand-made style draws its own margins**, as with the heroes. A machine that runs
  the game may have nothing to trim a picture with, so a face is kept as it came and
  whoever shows it enlarges it by 1.19 inside its arch: the margin falls outside.
- **Heads were cut by the arch here too** (20 Dec), and the cure is the heroes': the
  same wider framing in what is asked for, and the face hung from the top of its arch.
  A face drawn before that is framed the old way. Each machine notes which framing its
  faces were drawn with (`framing.json`, beside them), and the first update after the
  framing changes draws them again, once, under the same names, so that nothing that
  points at a face breaks. On the maker's machine that is about twenty-five faces, 20 to
  25 cents on its own picture key.
- **Nothing looks at these faces but the players.** The heroes' faces were looked at one
  by one before they shipped. These are drawn on each machine, unseen. What was found
  here is fixed at its source (the two instructions above), and one face in twenty may
  still come back wrong. `paracosm worlds art --people --force` draws them all again.

What two whole stories then showed (16 Dec, 86 cents; they are also the App Store's
screenshots):

- **Who someone is, under their face, was cut off in mid-phrase.** With a look in its
  notes, the narrator said who each person was and then everything that could be seen of
  them. The game cut that at its limit, and all four people of the first story stood on
  the table's page ending "ink-stained fingers and cracked…". What is kept of it is now
  at most 80 characters and ends where one of its parts does, at a comma, with no mark;
  and the narrator is asked for a short phrase, a dozen words at most. In the second
  story the four came back whole, between 67 and 78 characters.
- **A face came thirteen scenes late.** A boy came up the stair without a name, and the
  next scene called him by it. The narrator had been asked to list "anyone newly met",
  and by then he was not new, so he was counted as met only when the finale listed him
  again. It is now asked to list everyone who is in the scene, whose name its narration
  says, and who is not yet in its record of those met: a rule that still holds one scene
  later. In the second story each of the four was counted in the scene that first named
  them while they stood in it, and someone only spoken of (named in the seven scenes
  before the hero found him) was not.

`docs/design/STORY-STRUCTURE.md` has both, with the third thing those stories showed.

## A story's map

The app's Table tab had a list where its map should be: the places a story had been, in
the order it reached them. The owner's acceptance test marked that as a major fault (item
17), and on 21 Dec the owner chose what takes its place: **a drawn map, lit as you go.**

**What it is.** One picture of the story's places, seen from above, in the story's own
style, with nothing written on it. The app lays a night over it. Each place the story
has come to is a pool of light with its name by it, and a ring round the one the story is
in now. A place not reached yet is a faint mark with no name. Under the map: where the
story is, and "3 of 6 places found".

**Where it comes from.** As with the faces, from the story's hidden plan, and so from
the machine that wrote it.

- A plan's writer lists the story's places (`spine.SpinePlace`): what a scene there is
  headed with, how the place looks from high above in one phrase, and which of nine cells
  of the map it lies in, from top left to bottom right.
  `docs/design/STORY-STRUCTURE.md` has how a story knows which of them it has come to.
- The picture is asked for once (`media/maps.py`, `media/prompts.py`): the story's
  style; "an illustrated map of a small place seen from high above, like the endpaper map
  of a storybook"; each place as where it lies and how it looks ("In the very middle, a
  white lighthouse tower on a black rock"); and that nothing is written on it. No place's
  name goes to the vendor.
- After it has written the plans and drawn the faces, an update draws the maps that are
  missing (`tools/starterart.py`): eight for the eight starter stories, 6 cents. It needs the
  picture key; `paracosm media on` draws them when the key arrives, and
  `paracosm worlds art --maps` draws whatever is missing (with `--force`, all of them
  again).
- A map is kept in the data folder beside the plan (`worlds/<story>/map/`), named from
  the words it was drawn from: the style, and each place's cell and look. Where the
  machine has the means it is kept lighter, at the size it was drawn: the vendor's own
  file is three quarters of a megabyte, and every phone that opens the table fetches it. A plan written again that kept its places finds its map. One whose places changed
  has a new map drawn, and a story still being played on the older plan keeps the map it
  began with.
- Its address (`/v1/map/<story>/<name>.jpg`) is sent only to someone playing that story,
  and nobody who has not been sent it can work it out, so it is fetched without a sign-in.
- **A screen is told a place's name only once the story has come to it.** The API gives
  every place's position, and a name for those found and for no others. The picture
  itself holds every landmark, in the dark: that there is something in the far corner is
  the invitation, and what it is called is found out by going there.
- A story whose map is its own (one a player described, or a starter story on a machine
  that drew none) has it drawn after the first scene that follows its plan, for a player
  whose plan gives pictures. It counts as one of them, is asked for once in a story, and
  is kept beside that story for that player alone (`/v1/kept/`). A Visitor's own story
  has the marks and the count, with the list of places where the picture would be.

**The setting** is one command, and takes effect when the game restarts.
`paracosm set maps.drawn false` draws no maps and shows none, and the app lists the
places a story has been, as it did. `paracosm set maps.drawn true` is the game as shipped.

What drawing the first six showed (23 Dec, 5 cents, after two trials on 21 Dec):

- **All six followed their plans.** Thirty-four places across the six maps, in all five
  house styles, and each was drawn in the cell its plan gave it. None was lettered. A
  story set indoors came back as a cutaway of its rooms.
- **A place put in a corner is drawn a little way in from it**, because a hand-made
  style leaves a margin of its own. The light over a found place reaches about a quarter
  of the map's width, which holds that, and stops short of the middle of the next place.
- **A map is night whatever the story wears.** A sunlit story's own accent is made to be
  read on a pale page and was lost on its map, so its marks are drawn in lamplight.
- **A place's name was cut short.** One of three words, with a long one in the middle,
  ended in an ellipsis. A name now has a third of the map's width and three lines; it
  stands under its mark, and in the bottom row above it.
- **Nothing looks at these maps but the players**, as with the faces. Now and then one
  will come back with a place in the wrong cell, or with a shop sign that reads as
  lettering. `paracosm worlds art --maps --force` draws them all again.

## The house styles

A picture asked of a model with no direction comes back with the glossy rendered look
that every such picture shares. So every story's pictures are drawn in one of five ways a
person might have made them (`engine/src/paracosm/media/styles.py`):

| Name | What the picture model is told, word for word |
| --- | --- |
| `gouache` | Gouache painting, opaque colour, visible brushwork, a full natural palette, figures and objects drawn clearly, fine detail |
| `linocut` | Hand-coloured woodcut-style illustration, bold carved black lines, many flat colours, figures and objects drawn clearly, fine detail |
| `ink` | Pen and ink drawing in full watercolour, fine cross-hatching, natural colours, figures and objects drawn clearly, fine detail |
| `print` | Screen print illustration, crisp ink outlines, flat shapes in six ink colours, fine halftone shading, figures and objects drawn clearly, fine detail |
| `pulp` | Pulp adventure illustration of the 1950s painted in oils, dramatic light, saturated colour, figures and objects drawn clearly, fine detail |

A story is given one, once. A story on the shelf names it in its file (`house`), beside
its own colours and light (`style`): The Glass Ledger is a screen print led by magenta
and teal, Karrow Ford a woodcut led by torch orange and slate blue, Six Lights Below a
pulp adventure painting in deep teal and lamp yellow, Wither Hollow ink and watercolour,
The Silent Bell and Saffron Gate gouache. The story's own colours follow the style as
"The palette leans to …": they lead its pictures and do not fence them in. For a story a player describes, the opening's writer chooses one of
the five and says the story's colours and light beside it; a word that is not one of the
five is read as gouache, and the opening is never sent back for it. A story begun before
there were house styles keeps the style it began with.

What was learned by drawing them (15 Dec; 17 cents of pictures, 13 cents of openings):

- **A story's own words must say colours and light, and nothing that can be drawn.**
  "Black water, cold lamp beams" put water and lamps into every picture of Six Lights
  Below, the inside of a submarine and a face included. Four of the six files named such things. They were pared
  to colours and light and those four stories drawn again: each kept its look.
- **The opening's writers needed telling the same.** Asked of the three real writers,
  nine openings in nine named a house style on the list and none named a medium beside
  it, but their own words named fog, pines and instrument dials. Told to name nothing
  that could be drawn, nine more came back as colours and a kind of light ("rust orange
  and deep teal, sodium-yellow glow against blue-black dark"), with a light's source
  still named in some ("lantern", "strip lights"). A frozen-lake market came back as
  gouache from all three, a rusty submarine as pulp or print.
- **A drawing gets signed.** An ink drawing came back signed in its corner, as drawings
  are, so a signature is now named among what must never be drawn.

Not tried: a step-inside scene in the woodcut or the screen print. A scene's moving
picture is asked for in the story's style too, and the two scenes run so far were gouache
and a photograph.

### Full colour, and no paper (24 December 2026)

The five were first chosen on a board (15 Dec) and three of them were in two colours: a
linocut, an ink wash, a two-colour risograph print. After a first play-through the owner
said of them: "It's definitely unique. I think because it's so stylized, it hinders being
able to see the detail of the actual scene." And of every picture in an arch: "there's
always some gaps in the margins, where it doesn't perfectly cover the whole frame."

Both had one cause in the sentences themselves. 149 test pictures were drawn in five
rounds (three made-up scenes, each style, each wording), and what they showed:

- **A style that names an object is drawn as the object.** "On textured paper", "on
  cream paper", "deckled paper", a "paperback cover": every one came back with the
  paper's edge or the cover's worn corners round the picture, 5 to 15 hundredths of its
  width. One story's own "inks on black paper" drew a black border by itself. Said as a
  way of drawing and not as a thing, the same styles came back painted to their edges,
  all but a print's thin border now and then ("colours printed in layers" was enough to
  bring one back two times in three, so the woodcut says "many flat colours").
- **Every picture is asked for painted to its edges** (`FULL` in
  `engine/src/paracosm/media/prompts.py`), after what is drawn and before what must
  never be. On the styles as they were, that alone cured gouache and nothing else.
- **In full colour the scene can be read.** The same scenes were drawn both ways and
  shown to the owner side by side, in the arch, at the arch's shape. They chose full
  colour for all five, "but fix the clipping errors in the margins. You need some bleed
  around the edges." Each sentence now ends "figures and objects drawn clearly, fine
  detail". ("Rich detail" filled a lighthouse stair with onlookers nobody had asked for.)
- **A story's own colours lead and do not limit.** Set down bare after the style, two
  colours were taken for the only two there were. They follow it now as "The palette
  leans to …".
- **Every face keeps the colour of skin.** With no style left that prints in two inks,
  every face's prompt ends "Natural skin tones."

What a story began with it keeps: a story in play on the day of an update goes on in the
style it was begun in, word for word.

## A picture is drawn for its frame

The owner, of a scene's picture cut to the app's arch: "Anticipating that the post crop
will not have the same center area of focus, we should adjust the aspect ratio for a
better positioning in the frame."

- **A scene in the app is drawn wide.** The app stands a scene's picture in a low arch,
  100 wide to 45 high. Drawn four by three and cut to it, a picture lost its top and
  bottom fifths, and the heads of the people in it. The app's front end now tells the
  studio its frame (`Studio.frames`), and the picture is drawn at 1216 by 544
  (`arch_width`, `arch_height` in `engine/config/media.toml`) and told where its people
  go: "in the middle of the picture, shown whole, with clear space above their heads and
  at both sides". A chat shows a picture whole and still gets four by three.
- **The frame is never described to the picture model.** Told of "a low, wide frame with
  rounded upper corners", it drew the picture itself with rounded corners, in three
  styles of five.
- **A story's own picture is sixteen by nine**, the shape of the shelf's frame and near
  that of the arch a story opens and ends under. The tool that draws the shelf's
  pictures used to ask the cover model for a size, which that model ignores: left to
  choose, it drew eight stories' pictures in five shapes, two of them tall, and a tall
  picture in a wide frame showed its middle two fifths (the bell of The Silent Bell, and
  none of its village). The tool and the game now ask through one rule (`Piece.shape`).
- **A story's own picture shows nobody its words do not.** Told to put "the subject" in
  the middle, the model stood a woman in the middle of an empty hall and gave a suitcase
  on a terrace its owner. A story's player may choose any of six heroes.
- **The bleed.** Every picture in an arch, and on the shelf, is drawn eight hundredths
  larger than its frame (`BLEED` in `app/src/components/arch.tsx`), so that its own
  outer edge is outside the frame. A face keeps the enlargement it already had. The
  shelf's own pictures also lose a sliver at every side when they are made
  (`OPENING_TRIM`), for a chat, which shows them whole.
- **A map is not enlarged.** Its lights are placed by where its places lie in the
  picture, and a picture drawn larger would put each of them a little way off.

The shelf's eight pictures and its forty-eight heroes' faces were drawn again in the new
look on 24 December, and every one was looked at in each frame it stands in. The faces of
the people in a machine's own plans, and its maps, are named from the style they were
drawn in: the next update draws them again by itself, about four cents a story.

## How a prompt is built

The same way every time, in this order: the story's style, word for word, which is its
house style and then its own colours and light; one sentence of
what a camera would see (the narrator writes it with every scene); the fixed look of anyone
in frame; how the picture is to sit in the frame it will stand in, where it is drawn for
one; that it is painted to its edges; and what must never be drawn (text, a signature,
logos, and at PG-13 anything gory or explicit). Where all of that would run past what a
prompt may hold, it is the telling that is cut short and never the rules: cut from its
end, an over-long prompt lost "Nothing gory, nothing explicit" first.
**A name never reaches the picture model.** Where the scene names someone, their
look is put in the name's place: a name means nothing to a picture model, or worse, means
somebody real. Someone the story has met whom its plan gives no look is "someone", and
then "the same figure". A clip is told the same way, by the same looks. The prompt also
passes the game's own hard-line check, and the vendor's safety checker runs on what is
made.

**What counts as a name** (25 December 2026). Someone is called by a part of their name
as often as by the whole of it, so each word of a name stood for its person, wherever it
was and however it was written. A name may hold ordinary words, though. For a hero called
"Brenna the Bold", every "the" and every "bold" in a picture's sentence was replaced by
how she looks ("the <her look> old stone bridge"); "Old Marta" went the same way at every
"old", and her face was handed to every picture whose sentence had the word. Found behind
a narrower fault an independent reader reported in the scene to step into. Now:

| | |
| --- | --- |
| A name, or a word of one | Stands for its person where it is written as a name is: as the story itself writes it, or with its capital. "Bold" may be her, "bold" is a word; "al-Hakim" is found as it stands |
| The small words a name may hold ("the", "of"), and a word the name itself writes small ("Maria della Torre", "Gwen ap Rhys") | Written either way inside the whole name, and nobody by themselves |
| The small words of family names ("van", "del") | The same, but one that opens a name with its capital may be its person: "Van Ostrand" is "Van", "Jan Van Dorn" is not |
| What their name says they are: a rank, an office, a calling ("Corporal Hask", "Tam the Ferryman", "The Wanderer") | Stands for them in a picture's words, and a clip's, however it is written, as it always did: "a broad-shouldered corporal". Only where one of the story's people carries it and no other does, only words from a fixed list of ranks and callings, and never one their own look says of them |
| What their look says | Does not come into it otherwise. He is "Red" for his red hair, and Tom Black wears a black coat |
| What is given up | A word of a name that opens a sentence has its capital whatever it means there: "Old nets hang from the rafters" is read as Old Marta, and "Black smoke" as Tom Black. A rank the list does not hold is left as it is written, and its person is then drawn from the sentence's own words |

**Measured, and read again, the same day.** The first form of this fix read by capitals
alone, and two things went with the ordinary words. Both were found before the day was
out, one by measuring and one by the independent reader's second pass.

A rank went the way of the ordinary words. The first form was run beside the old reading
over the 876 picture sentences of 38 stories played on real models:

| Over 876 real picture sentences | The old reading | Capitals alone | As it stands |
| --- | --- | --- | --- |
| An ordinary word of a name taken for its person ("old") | 9 | 0 | 0 |
| Someone spoken of by rank and by nothing else ("a broad-shouldered corporal"), put in by their own look | 26 | 0 | 26 |

Two of the 26 were not the person the story names (an apprentice, written as a "pilot"
beside the story's own pilot): the old reading took them too. In the owner's own three
runs neither reading changed a picture's sentence; one story has someone whose last name
is an ordinary word, which its telling used twice, and no picture was made of those lines.

And a name was no longer found as the story itself writes it where the name holds a
small word of its own: "Yusuf al-Hakim" left "al-Hakim" in the picture's words, and
"Maria della Torre" was described twice over. A first name that is also a small word of
family names ("Del") was nobody, and so was anyone whose look explains their name. None
of the 185 people in those 38 stories has such a name, which is why the measure did not
show it and a reader did.

Who is *in* a picture is asked the same way, and by it each person's face is handed to
the picture model or kept back. For the faces, everyone the story has met is asked about
at once: of two corporals, "a corporal" is not known to be either, and neither face is
handed over on a guess. For the hero's own face each is asked alone: of two corporals it
is still somebody, and so not a picture of the hero.

In a writer's own words for a scene to step into, a rank is left as it is written: "the
wanderer in the cloak" is how the hero is told there, and a rank is not a name
(`docs/design/WALK.md`).

## The same people in every picture (24 December 2026)

The owner's first play-through: "check all the generated images for this run because the
characters don't match". Three things were wrong, and each was seen in a whole story
played with every scene pictured.

| What was seen | Why | Now |
| --- | --- | --- |
| The hero in the pictures was not the face beside their name | A story's ready hero has a face, shown where the player chooses who to play. Their scenes were drawn from a second portrait, made for the story from the same words and never shown | A ready hero is drawn from the face that was shown (`Studio._ready_face`). No portrait is made for them |
| Nobody else matched their face | Everyone but the hero was drawn from words. And the narrator was told to write a picture's sentence with no names, so the game could not tell who was in it | The narrator names everyone in a picture's sentence (`prompts/narrator.md`). No name is sent: each is put in by their look, and the picture is drawn from their face as well, the hero's first and two more at most (`Studio._faces_in`, `MAX_FACES_IN_FRAME`) |
| One face, and everybody had it: a wall of soldiers who were all the hero, an old man alone at his bench in the hero's coat | The picture model puts a face it is handed on whoever it draws | The picture is told whose face each one is and that they are in it once (`drawn_from` in `media/prompts.py`). The hero's face is handed over only where the hero is in the picture: a sentence that names others and not the hero is one the hero is looking at (`Studio._hero_in`) |

Two stories were played again afterwards, 24 pictures. In both, the hero and the three
people each story met were themselves from picture to picture: the same faces, hair and
clothes as the faces on the story's page. Twice in the 24 a person was drawn two times in
one picture. A hero is still sometimes drawn younger than their face. More than three
people in one picture have not been tried: a fourth is drawn from words, as before.

People's faces are found where they already were: beside the plans on the machine that
wrote them, or kept beside the one story that met them. Where the maker has turned
people's faces off (`paracosm set faces.people off`), only the hero's is used.

### Described and not named, the ending, and the sentence (24 December, evening)

A story of the maker's own, with every picture looked at beside the faces on its page:
six of thirteen showed a named person as somebody else. A man the player had met was
himself in three pictures of seven; the hero was a different woman in two.

| What was seen | Why | Now |
| --- | --- | --- |
| People the story had met were drawn as strangers | The narrator is told to name everyone in a picture, and described them instead ("a heavyset man in an oilskin coat"). No name, so no face | The narrator is told again, with the reason and an example, and to write nothing of how a named person is built, coloured or dressed. And someone a sentence plainly describes is drawn from their face all the same (`described`): the sentence has a word of what they are, from the head of their look, and something more of theirs. What they wear is not enough alone: a hero in a borrowed jacket is not its owner |
| The hero came out as someone else | The narrator described her too, in words her look does not hold | The same rule: a name is all that is written of them |
| The story's last picture showed its hero as a different woman | An ending's picture was drawn by the best model, which takes no faces | Where a plan keeps its people recognisable, an ending is drawn from their faces, as every scene was, at a cover's shape |
| Three pictures lacked the person their scene was about | The sentence was cut at 300 characters with a mark where the rest had been, and the scene's subject came last in it | It is cut where one of its parts ends, at 420, with no mark, and the narrator is told to begin with whoever the scene is about and to keep to 45 words |
| Someone's face was drawn bound, as they were at one moment of the story | Their look said so | A look says nothing that passes: no wound, no bonds, nothing held for the moment |
| Three pictures were in daylight, in a story that is one night | The sentence did not say | It says where it is and what the light is, every time |

Three real pictures, about three cents. An ending drawn from two shipped faces at
1360 by 768: both people themselves. One sentence that describes a man without naming
him, drawn twice: with his face handed over he is the man in his face, and without it,
as it was, he is a slimmer and younger stranger in a tie.

**Not done.** Someone drawn before the story has named them (the plan's people are named
when they are met) is still drawn from words, and the face made for them later may not
match. Paper still shows at an edge of many pictures in a chat, which shows them whole:
nine of thirteen in that story. The maker was asked whether to trim them on the server
(Review 11, 24 December), with an imaging package or more slowly without one, and chose
to leave chats as they are. Lettering turned up in six, where none is asked for.
The hero's coat is whatever their portrait wears.

## People look as the moment is (24 December 2026)

The owner's own stories, once their packs could be opened: a hero who grinned through a
robbery going wrong, in picture after picture and for the whole of a clip; and onlookers
smiling, in the picture of a scene that had them hostile.
"Different expressions, like laughing where it wasn't appropriate."

Twenty test pictures and two test faces found four causes, and each has its cure.

| What was seen | Why | Now |
| --- | --- | --- |
| A hero smiling in every scene | Their look said so. A look stands in for its owner's name in the sentence of every picture, and four of the shelf's heroes had "an easy smile", "grinning" or "cheerful" in theirs | A look loses the look on its face wherever it stands in a scene, a clip or what a picture is told of its faces (`at_rest` in `media/prompts.py`). New looks are written without one (`prompts/planner.md`, `prompts/hero.md`) |
| The smile still there with the word gone | The picture is drawn from the hero's face, and the look on that face goes with it: handed a face that smiled, the picture model drew the smile at a vault door with the alarm going, eight pictures in eight | A face is drawn at rest (`AT_REST`). The five shelf heroes whose faces grinned were drawn again. The faces of the people in a machine's own plans are drawn again by its next update, once, about four cents a story. Every picture drawn from faces is told that the look on each is the moment's, "whatever it is in a reference picture" |
| A crowd with pleasant faces at a wreck, onlookers smiling at a hero they accuse | Nothing told whoever writes a picture's sentence to say the faces, and a picture model gives a pleasant one to anyone it is told nothing about | The narrator, the opening's writer and the chronicle's are told to say what is on each face and how each person stands (`prompts/narrator.md`, `opening.md`, `chronicle.md`). The same harbour crowd, told "grim-faced and silent, an old woman with her hand over her mouth", was drawn so, two in two |
| A hero alone at a door, drawn among five men in suits | Found on the way. A picture drawn from a face was told "everyone else in it has a face, hair and build of their own", to stop one face being given to everybody. The model took it for news of other people: strangers in eight pictures of eight, with a sentence that said the corridor was empty | It is told "nobody else in it has their face". The hero then stood alone, eight in eight |

What is left: a face that smiles, handed over with a sentence that says nothing of the
face, still smiles a little (two in two). That is why the faces were drawn again and not
only the words changed. A face kept beside one story (someone met in a described story,
a hero of a player's own) is not drawn again, and keeps the look it has. A face at rest
makes a calmer picture than its sentence asks for: told "eyes wide with alarm", the hero
drawn from one looked wary and no more. Wary at a vault door is right; a grin is not.
Shown the five shelf faces as they smiled and as they were drawn again at rest, the
maker kept the calm ones (Review 11, 24 December).

## A clip is the scene happening (24 December 2026)

The same play-through: "anything that's motion doesn't really have any action. It's
maybe someone's arm moves or something, or the colors shift". A clip was asked for "slow,
small movements: weather, light, breath", and that is what it gave. Six test clips from
two stills settled it: asked for small movements, soldiers at a wall stood still for five
seconds; told what happens, the ladder went over.

A clip is now told three things (`clip_prompt`): what its still shows, how the scene
ended in the narrator's own closing words (put in the third person, since a film has no
"you"), and that it is to happen, in real time, in one shot, with the camera pushing
slowly in. Someone both parts name is described once. The closing words pass the same
check a picture's words pass; where they would not, the clip is made from its still's
sentence alone, and is not lost.

Four endings filmed this way in whole stories: an old man takes a bell rope in both hands
and pulls; three soldiers turn to watch a column ride onto a bridge as the camera goes
past them. Five seconds is still five seconds: one thing happens, not a scene.

## The longer clip is told a start, and each thing that happens (24 December 2026)

The clips in the owner's own story were not the five-second kind. Their machine has the
longer kind switched on (`steered_clips`), and its pack held three of them, 21 seconds
each: a man looks up from his hand and smiles, for the whole clip; people stand in a
corridor; a thing is dropped in the first second and nothing follows. The fix above
never reached them, because the longer clip is told what to do by other code.

It was told two things: the still's sentence, and then, at a fixed step part-way
through, "how the scene ends". The model's maker says how to tell it, in a guide of its
own, and that is not it:

| The maker's guide | What the game did | Now |
| --- | --- | --- |
| A first prompt of six parts: who is there, where, the light, the mood, the style, the camera | The still's sentence | Six parts, in that order (`ShotList.steps` in `media/sequence.py`) |
| Four or five prompts in all. "Avoid single follow-ups (no arc)" | Two | A start and three or four things that happen |
| Each later prompt says the subject again, then one new action, what the surroundings do, the same light, the same camera line word for word | One sentence of how the scene ends | Built so by code: the subject again in short, one thing, the light as first said, and one camera line used for every prompt (`CAMERA`) |
| Each begins where the last has had time to play | One change at a fixed step | Each begins at a step of its own: the first once the start has had a step, the last five steps before the end, the rest evenly between (`turns`) |

**Who writes it.** The top writer is given the picture's sentence and the scene as the
player read it (`prompts/clip-sequence.md`), and answers with the parts: the subject, the
place, the light, the mood, the subject again in short, and the things that happen, one
to a line and in order. It is told to take them only from the scene, to put nobody in
the clip that the picture does not show, to name nobody, and to say nothing of cameras.
Code does the rest: names become looks, every part passes the check a picture's words
pass and is cut at a sentence's end, the style and the camera line are the game's own,
and a list with fewer than three things in it is not used. It costs about a cent a
clip, on top of the four cents the clip costs. If the writer declines, or twice writes
something that cannot be used, the short clip is made, as for any other trouble.

**What is kept.** Every prompt sent is kept beside the clip, a line each, and a maker's
pack holds them.

**What has been seen, and what has not.** The writer was run for real on the three
scenes of the owner's story that had clips. Its first lists put the hero into a picture
that showed one other person, so it is now told that a picture of one person is a clip
of one person. After that the three lists read as the scenes did, three or four things
each. No video could be made from them that day: the vendor refused every start, the
game's account there having run out of credit (below).

**Seen for real, and two things changed for it (24 December, late).** With credit back,
one scene was made four times from one still and one shot list of a start and four
things (a lock worked, a lamp lifted, a door hauled open, a man stepping through after),
22 seconds and four cents each, plus a cent for the list:

| How it was made | What the clip showed |
| --- | --- |
| As first written: the camera "holds the scene as it is framed and pushes in very slowly" | A zoom for the whole run. By 12 seconds one face filled the frame, by 16 both people had left it, and it ended on a wall in the rain. Nothing of the list could be seen |
| A static shot, the camera neither moving nor zooming | The frame held. She bends to the lock, he lifts the lamp and it lights the wall, she stands. The fourth thing never came |
| The camera line the game now uses (`CAMERA`), the same idea in words that fit any still | The same three things, each four to five seconds after its step began. The fourth, begun two steps from the end, never came |
| That line, and each thing begun sooner (`turns`: steps 1, 3, 5 and 7 of 12, where they had been 2, 5, 7 and 10) | She works the lock, looks back, rises and goes out through the door; he waits, then ducks after her with the lamp held out, in the last second. The lamp being lifted, second on the list, is not clearly there |

A slow push suits five seconds (the short clip keeps it); over twenty-two it is a zoom
with no end. The maker's guide asks for a shot, an angle and a focus said the same way in
every prompt, and that is now all the line does. And a new prompt does not show at once:
it takes two or three steps, longer when the thing before it is still being done, so the
last thing has to begin well before the end.

One scene, four clips: enough to change the line and the steps, not enough to say how
often every thing on a list is shown. A thing that is replaced before it has shown can
be passed over, as the lamp was in the last clip.

## What was asked for is kept beside what was made (24 December 2026)

When the maker said the people in the pictures were not the people in the story, and that
a clip did nothing, the first thing to look at was what whoever made each one had been
told. It was written down nowhere: only the scene's sentence was kept, and the words
actually sent were built and thrown away.

Now the words sent for a scene's picture and for a clip are kept beside it (the `detail`
of its line in `media`), names already taken out. `paracosm story pack` puts them in a
maker's pack with the picture itself, fetched back from Telegram by the name it was sent
under, and with the faces the player was shown, so the three can be laid side by side.
What was made and never sent (a hero's portrait, the still a clip was made from) is
fetched from the vendor for the day its address lasts, and from nowhere else.

## Once, and only once

A job that runs twice (a crash, a retry) pays once, counts against the plan once and sends
once. The row in the `media` table is what makes that true: it remembers what was made and
whether it was sent. A send whose fate is unknown is never tried again: a picture twice is
worse than a picture missing.

Spending is held three ways: the plan's allowance, the budget line the player's play is
booked to, and a ceiling for the day across everyone (`daily_usd`, $5 to begin with). The
maker is told once when the ceiling is reached, and `paracosm media off` pauses everything
but the starter pictures.

## What trying it for real showed

Rehearsed on a real service (its own user, real threads, a stand-in Telegram over HTTP)
with real pictures, voice and a clip:

- **It works as a chaser.** Scene, then picture two to four seconds later. A voice note
  arrived before its picture, because speech is quicker to make than a portrait.
- **The hero stays recognisable.** Three scenes drawn from one portrait kept the same
  face, hair and coat, and the style held. This is worth the extra tenth of a cent.
- **Negation does not work in a picture prompt.** "A bell with no clapper" drew a clapper.
  "A bare iron hook where its clapper was cut away" drew the hook. Opening lines are now
  written as what is there, not what is missing.
- **Lettering still creeps in.** A neon street scene grew signs with nonsense writing on
  them in spite of the instruction. It is rare and harmless, and not solved.
- **The queue hides a refusal.** A request with a wrong setting is accepted, reported as
  COMPLETED, and refused only when its result is fetched. The adapter treats that as the
  refusal it is. While work is in progress the status address answers 202, not 200.
- **A player who races the game wastes pictures.** Tapping the moment a scene appears, a
  script outran two pictures: they were made, paid for (under two cents) and not shown,
  because the story had moved on. A person reads first. The loss is bounded by the plan's
  allowance.
- **A real bug was found and fixed:** the game's own user could not save a new key beside
  its keys file, because the folder belongs to the administrator.

## The illustrated chronicle

A finished story retold in three chapters (how it began, how it turned, how it ended), each
with a picture of its own, sent as three photographs with the chapter as the caption. It is
the one thing here made to be kept, and the first thing sold one at a time.

| Step | Done by | Cost |
| --- | --- | --- |
| The retelling: three chapters of 70 to 100 words, and one picture sentence each | The top writer, from the story's own journal and its last scene (`engine/prompts/chronicle.md`) | About $0.04 |
| Three pictures, 4:3, in the story's style, with the hero as described on their sheet | The key-art model | $0.144 |

- **Asked for** from a finished story's card in `/saves`. The button is only there when
  pictures are switched on.
- **Paid for** with a plan's `chronicles` allowance, or with a credit bought on its own
  (100 Stars; the product ships switched off). Neither is taken until the first chapter has
  arrived. If the writer or the picture service fails before that, nothing is taken and
  the player is told so.
- **Made once.** The words are kept beside the story as soon as they are written, and each
  chapter has its own row, named after the story. If it stops half way, asking again
  illustrates the same words, sends only the chapters that are missing, and takes nothing
  more.
- **Never sold on someone else's world.** A credit cannot be used on a story built on a
  named property (the `oneoffs_on_inspired` switch); a plan's own allowance can, because
  that is not a sale of that story.
- **Checked** like every model answer: three chapters, each with a title, a text and a
  picture; text trimmed to fit under a photograph at the end of a sentence; and no
  machinery (dice, "turn 3") showing. The record goes to the writer between markers, as
  material and never as instructions.

One real run on 12 Dec (`claude-fable-5.2` through OpenRouter, then three key-art pictures)
cost $0.19 and took about 70 seconds: the retelling kept to the record, and the hero was
recognisably the same person in all three pictures. The cost model still carries the
plan's assumption of $0.40 a chronicle until play measures it.

## One piece for one scene, in a chat

A clip begins on the picture of its scene. In a chat each is a message of its own, so an
ending with both was the same scene twice over, which is how the private test saw it
(15 December 2026). In a chat a clip now stands in for its picture: the picture is still
made, because the clip is made from it and an ending's is kept with the story, but it is
not sent. It waits with the clip's job, and is shown after all if the clip cannot be made
or nobody has one left. Where a scene is drawn under its picture (the app), the picture is
part of the page and the clip comes under it, as before. Which platforms show one piece is
`ONE_PIECE` in `media/studio.py`.

## Not done here

- **The longer cutscene is built, and switched off.** The plan named a second way to
  make a clip: twenty to thirty seconds, steered through a change, on Reactor's Helios.
  It is `media/steered.py`, made with ordinary web requests and nothing installed, run
  for real on 14 December 2026: 22 seconds for four cents. It is tried first where it
  fits (a chat, with `paracosm switch steered_clips on`) and the five-second clip from
  fal is made if anything goes wrong. See [`WALK.md`](WALK.md), "Cutscenes". Told as its
  maker's guide says (above), it has not been watched yet.
- **A cutscene where a chapter closes** is Architect's (`chapter_cutscenes` in the price
  list), out of the same ten a month.
- **A side-by-side test of picture models.** The plan listed alternatives to try against
  the defaults. The defaults were tried and are good; the alternatives were not.
- **Keeping art for the app.** On Telegram nothing needs keeping. The app will need the
  pictures worth keeping stored somewhere of our own; that comes with the app's API.
