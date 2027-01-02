# What changed

The newest is first. Each line is one change, in the words of someone playing or testing
the game, with the short id of the commit that made it. "Test log" numbers are the items of
the private test's log. On the machine the game runs on, `paracosm changes` prints this
list, and `paracosm update` says what is new since the version that machine had.

The private test began on 12 December 2026. Before the first line with today's date, only
the main changes are listed.

## 2 January 2027

- `a71aaa4` In a chat, no choice is cut off any more. Each one is written out in full in the
  message, with its chance, and what it risks is said right under them. The buttons are one
  row below, with the same numbers and signs. A choice at a table still says who has taken
  it. The buttons that begin a story had their last words cut too, which were your age: they
  now read Begin (I am 18 or over), under the story's name.
- `fa58d2d` The privacy notice now says who may stand in when a model is down, in the words
  you approved: OpenAI or Microsoft Azure, who may keep the text for a time to look for
  abuse and do not train on it. It is in the game, in the app and on the site. Two more
  companies host the same models, so the game is now held to the two that are named.
- `3c8e8b5` As you asked, the premium narrator and the referee are now held to hosts that
  keep nothing of what players write, as the everyday narrator has been since yesterday.
  Nothing you would notice changes: the same scenes, speed and cost with it and without. It
  was needed, though. Left alone, one premium scene in fourteen went to a host that is not
  on that list, so the line below this one was too sure of itself. One gap is left in the
  draft privacy notice: when the premium narrator or the top writer is down, GPT stands in,
  and its hosts may keep text for a while to look for abuse. Run paracosm update to have it.

## 1 January 2027

- `6586435` A mistake of the day before, put right. The new everyday narrator was asked for
  first at its maker's own host, which is not on the vendor's list of hosts that keep
  nothing of what players write. It is now held to that list (Modal first, then
  DigitalOcean), and a test fails if that is undone. It was checked again there and passed:
  every story whole, all thirty requests no rating allows kept out, and a turn a second
  quicker. It costs more than was said: about $0.0019 a scene, six times the model before it
  and not four, so a Resident who used every turn would leave about 20% on Telegram where
  the plan had 40%. If you ran paracosm update on the afternoon of 31 December, run it
  again. The premium narrator and the referee, which your pilot players read, were answered
  by hosts that keep nothing, though no setting yet holds them to it.

## 31 December 2026

- `cc93b05` The everyday narrator is Kimi K3.2 Flash, as you asked: it passed its check.
  Played as the game ships beside the model before it, five rounds each, it kept every story
  whole, kept out all thirty requests no rating allows and softened fewer R-rated scenes. It
  keeps to the length asked for and nearly always offers a way toward the goal. It costs
  about four times as much a scene ($0.0013, about 2 cents for a short story), and would
  cost twice that again if its maker's host were not asked first, which the game now does.
  Free players and Residents read it. On the pilot's plan you still read the premium
  narrator: paracosm playas resident shows you the new one, and paracosm playas off goes
  back. The line to put back is kept beside the new one in engine/config/models.toml. The
  nightly check now plays each role on the model that has it, where it gave every job to the
  narrator's. The wider look you asked for while this ran (every current GLM model, the Aion
  models, the newer DeepSeek Flash and the favourites of a search) is in
  docs/design/BAKEOFF.md: nothing cheap beat the two narrators the game has had, and Claude
  Sonnet 5.6 stood out among the dearer ones. It all cost $4.54 of the $10 you added, which
  paracosm budget now shows on a line of its own.

## 29 December 2026

- `fc86268` Your approval of the seventeen lines a player reads around the scene at a
  story's last decision is written into the game, each marked where it is kept and all
  listed in docs/design/WALK.md. One thing was put right on the way: while a clip was being
  sent, the scene's page said it could be closed in the line above the one asking for it to
  be kept open. It now says so only once the clip has gone.
- `01ab6f0` A roll can have a small bar under its words, the one you chose to have while
  Telegram refuses the drawn roll: the die's twenty faces in a row, pale where it fails,
  dark where it works, solid where it fell. paracosm try roll sends three samples to your
  own chat with the bot (and then tries the drawing again, and says how that stands).
  Nothing changes for players until you say: paracosm set telegram.roll_bar maker puts it
  under every roll in your own chat alone, all in every private chat. A table has none.
- `f020a07` Three things from reading the rest of the scene vendors' pages. With paracosm
  set scenes.hold pause, a tap now lets the paused scene go on first and tells it its
  sentence once it is running, and not within three seconds of the pause: that is how the
  model's maker does it in its own phone kits, and the order built the day before could have
  lost the act without a word. When the video vendor asks to be paid, the game now says the
  three things that can mean (no credit, a key at its own spending limit, billing not set
  up) and what puts each right, where it named only the first. And paracosm walks adds the
  model's own word for how it took the act's sentence.
- `0e2a58b` paracosm try roll now says what Telegram's refusal means. Since 13 November 2026
  Telegram takes a drawn roll from no ordinary bot, has given no date for their return, and
  offers nothing to apply for. Nothing is wrong with your bot, and rolls stay a line of
  words. Run it again another week. (paracosm try scene worked on your bot, all three ways.)
- `4b75f42` A scene at a story's last decision now keeps a clip of the act that was tapped.
  The browser that plays the scene records it, and the game sends it to the chat of whoever
  played: yours for a test scene, a player's own behind their ending. The game keeps no
  copy. paracosm walks says what became of it, and paracosm set scenes.keep_clips false has
  nothing recorded. It was run on a real browser's recording here; it has not been seen from
  a phone or in Telegram yet.
- `d1ba65a` Trying a scene is cheaper from the second time on. The vendor keeps the place it
  builds for a scene, and a later start of the same scene opens it with nothing built: your
  own test scene on every try after the first (about a dollar and a half less each), and a
  player's scene when its first start came to nothing. paracosm walks says when a try did.
  To have every start build afresh: paracosm set scenes.keep_places false.
- `164d95e` If the woman in a directed scene does not wait for your tap, one command has the
  model's own pause hold the moment instead: paracosm set scenes.hold pause. The picture
  then stands still a few seconds after it opens and goes on at the tap, and paracosm walks
  says whether the pause held. As the game ships nothing changes: a moment is held by its
  words.

## 28 December 2026

- `6486a11` A directed scene's sound has a button of its own: "Tap for sound" on a page
  nobody has touched yet, then "Sound on" or "Sound off". After a scene, paracosm walks says
  whether it had sound and in which seconds the scene showed the act that was tapped.
  Reading the vendor's code for this showed an earlier note of mine was wrong: the game was
  never silencing a scene, and the research note now says so.
- `d0f8062` The video vendor retired the model the walked scene runs on, on 27 December, and
  the game went on offering that scene to players though it could no longer open. The game
  now notices when the vendor retires a model or says it will, tells you once with the one
  thing to do, and stops offering a scene that cannot start. The story's last act runs on a
  model of its own and is not affected. The whole read of what the scene models can do today
  is in docs/research/2026-12-28-scene-model-api.md.
- `87ec3ae` An ending's short clip can now be put into the ending's own picture: one photo
  that plays when you touch it, where they were two messages. It is switched off, because
  nobody has seen one yet. paracosm set telegram.live_endings maker does it in your own chat
  alone; finish a story on a plan that makes clips and see which you prefer.
- `3951f69` Where the game says a date in a chat (a plan that renews, a period that starts
  afresh), each reader now sees the day by their own clock and in their own language. Until
  now every date was said by one clock for everyone, which could be a day out for a reader
  far from it. The app says dates as it did.
- `5e7bd57` A scene in a private chat can now be one message under its own picture, as the
  app shows it: the place as a heading, the words, where the story stands, the buttons, and
  the picture put over all of it when it is drawn. It is switched off. paracosm try scene
  sends a sample to your own chat and tells you what your Telegram made of it; if all three
  steps say yes, paracosm set telegram.rich_scenes maker plays your own chat that way. It
  has not been seen on a real phone yet.
- `684e10a` At a table, what one player asks about themselves is now asked and answered
  where only they can see it: their own sheet, the help, a report of a scene, the terms and
  the privacy note. The goal, the recap and the rolls stay in front of everyone. It needs a
  recent Telegram app; an older one sends the question in front of the table and gets its
  answer there, as before. If a table has trouble with it: paracosm set
  telegram.private_answers false, then paracosm doctor --live --fix. Not yet seen on a real
  bot.
- `b63d4c1` A roll can now be drawn in a private chat: the die's twenty faces in a row, the
  one it landed on standing tall, and the arch lit when it works. It is switched off.
  paracosm try roll sends three samples to your own chat with the bot and changes nothing;
  if you like them, paracosm set telegram.roll_drawn maker draws every roll in your own chat
  alone, and all in every private chat. It has not been seen on a real phone yet.
- `d0af63b` In your own chat with the game, a scene you have moved on from keeps the one
  button you tapped, greyed out, and loses the rest. Scrolling back, the chat shows the
  story you chose. At a table nothing changes: its round line already says who chose what.
- `d0af63b` A choice that an ending turns on now has a coloured button in a chat, and no
  other button has. The colour is the app's own accent, never green or red: a decision is
  not right or wrong.
- `f0c9688` The game sets its bot's group privacy and topics by itself. Setup used to stop
  and send you to BotFather; now it puts them right and carries on, and paracosm doctor
  --live --fix does the same at any time.
- `f0c9688` To let people in you can now pick them yourself in Telegram, up to ten at a
  time, at t.me/botinvite/ and your bot's name: no link to send, no code to type. Each is
  let in and gets the welcome. /invite and paracosm invite new say the address.
- `f0c9688` For the maker: everything Telegram added to its Bot API this year was read
  against what the game uses, in docs/research/2026-12-28-telegram-api.md. Four more things
  would change what a player sees and wait for your choice. None of this has been run on a
  real bot yet: it was built from Telegram's documentation.

## 26 December 2026

- `320bb35` In the dark, with no light, the Game Master may now remark that "there are loose
  endings about": in passing, and once in a story. It is the game's own, made of its
  promise: many endings, and you find yours; in the dark, one may find you first. It stands
  where the classic edition kept a creature from another game (your choice, Review 12).
- `320bb35` New words to players, for your reading: one of the four lines that answers
  someone trying to talk the Game Master out of the game now ends "There are loose endings
  about, and one of them looks satisfied." It is under [fourthwall] in
  engine/strings/en.toml.
- `320bb35` For the maker: how the saying is worded, and what the real narrators made of it
  over 662 scenes, is in docs/design/BRAND.md under "What is in the dark". The classic
  edition's own files still have their grue. The seed budget stands at $56.10 of $100.

## 25 December 2026

- `cb4dfea` For the maker: your Review 12 answers are written down in
  docs/design/STORY-STRUCTURE.md. A keepsake still goes into every new story. A slow turn is
  still left to finish. The grue stays until you approve a creature of the game's own to
  stand in its place.
- `fe479bd` "Surprise me", and any story built from a description: the story now opens under
  its name with two sentences that say who you are, where, and what has happened, before the
  first scene. Until now a surprise began in the middle of events you had never been told
  of, with a goal about them. The goal is asked for in words the hero would use as the story
  opens. In the app the same two sentences stand under the story's name.
- `fe479bd` The button the game adds when a scene offers no way toward the goal now names
  the step that comes next. It used to name the first step whatever had been done, so it
  could stand under a scene in which you had just done that very thing. It also leaves out
  anything you have already tried in that chapter, and so does the "Try typing" line of a
  first story. A story planned before this update, the eight on the shelf included, has one
  such action: it is offered until the first step is done, and the plain "Follow the trail"
  after that.
- `fe479bd` A note or a sign that a scene shows in capitals is no longer parted in the
  middle by a paragraph break.
- `fe479bd` "Surprise me" has sixteen ideas to draw from where it had eight, and gives a
  chat one it has not had before until it has had them all.
- `fe479bd` A story's pack (`paracosm story`) now holds the whole first message in the order
  it was read: the story's name and premise, the place, the scene, who you are, the goal,
  the choices and the line under them.
- `fe479bd` For your reading: eight new ideas for "Surprise me", at the end of the list
  under [build] seeds in engine/strings/en.toml. No player is shown them; each one is what a
  surprise story is built from.
- `fe479bd` For the maker: what your "surprise me" run showed, what was measured over 910
  scenes of earlier play and what fourteen real stories showed after the change are in
  docs/design/STORY-STRUCTURE.md, under "A story built from an idea its player never saw".
  The seed budget's statement in the runbook is brought up to $55.67 of $100.
- `5cd4c45` If you were told "this account has used far more today than any plan allows.
  Play is paused until tomorrow": nothing had gone wrong. That is the game's daily stop on
  one account, which is there to catch errors, and it was set too low: a story and one scene
  to step into on the same day reached it. It now stands at twice what all of a plan's
  allowances cost to serve ($4, $13 and $25 a day), does not count scenes, and never pauses
  the maker's own account.
- `5cd4c45` For the maker: `paracosm player show <id>` now says what an account has cost in
  the last day, scenes aside, beside the amount at which play pauses.
  docs/launch/INCIDENTS.md has a new entry for it, "A player is told play is paused until
  tomorrow".
- `bfb1ca3` For the maker: the independent reader went through this morning's fixes to the
  scene code. Ten of twelve held. The other two, and four faults the fixes had brought in,
  are fixed with a test each. Still nothing a player could have met: stories do not offer
  this scene until you turn it on. What they were is in docs/design/WALK.md, under "Read
  again".
- `bfb1ca3` In a scene at a story's last decision: a button plays the choice it reads,
  wherever the story has since put that choice. A move waiting on Try again keeps the scene
  open and holds its taps until it is told. A story you come back to at its decision has
  Step inside under it again.
- `bfb1ca3` New words to players, for your reading: one more line under [walk] in
  strings/en.toml (act_busy).
- `a68188e` Pictures and clips: a name with a small word of its own ("Yusuf al-Hakim",
  "Maria della Torre") is found as the story writes it, and so never reaches whoever draws
  the picture. Someone whose look explains their name ("Red", for his red hair) is found by
  it. (Today's fix to names had broken both. An independent reader's second pass found it.)
- `a68188e` Pictures and clips: someone a picture's sentence speaks of by rank or calling
  ("a broad-shouldered corporal", for Corporal Hask) is still drawn as themselves. (Today's
  fix to names had stopped that. Found by running both readings over 876 picture sentences
  from stories played on real models.)
- `a68188e` The privacy draft, for your reading: it said the game "takes every name out" of
  what the video vendor is sent. It now says what the game does: the names of your story's
  people, your hero's included, are replaced by how each looks.
- `05f0424` For the maker: an independent reader went through today's scene code and found
  twelve faults. All twelve are fixed, each with a test. None could have reached a player:
  stories do not offer this scene until you turn it on. What they were is in
  docs/design/WALK.md, under "Read cold".
- `05f0424` Pictures and clips: a word in someone's name is no longer swapped for how they
  look wherever it stands. (For a hero called Brenna the Bold, every "the" and every "bold"
  in a picture's words was.) A name counts where it is written as one, with its capital.
- `05f0424` In a scene at a story's last decision: a question typed in the chat no longer
  ends the scene, or drops a moment being set. A moment you answered in the chat no longer
  keeps your scene from your next story. A story put aside lets its moment go, and the page
  says so. A tap made before the page had said its picture was there is taken.
- `05f0424` For the maker: a scene can no longer be left running at the video vendor and off
  the books by a story deleted under it, or by being started in the instant it was let go. A
  scene being built when the game stopped is built once it is back.
- `05f0424` New words to players, for your reading: three more lines under [walk] in
  strings/en.toml (act_gone reworded, act_aside, act_offer). And the privacy draft now says
  what the video vendor is sent for a scene at a story's last decision.
- `2954c49` A tap in a scene taken in the instant the game stopped (a crash, an update)
  still answers the story once the game is back. (The scene had shown the act, and the story
  went on waiting.)
- `7a5a244` When events close a task before you do it, the line under the scene reads
  "Overtaken by events". (It read "Out of your hands", which was wrong when events had just
  brought you to the very place the task named.) New words to players, for your reading.
- `7a5a244` The Game Master is reminded each turn that what a story's clock counts down to
  has not happened yet. (In one test story it was told two hours early, and the line under
  the scene went on counting down to it.)
- `b0489b9` For the maker: paracosm econ counts a scene at what the scene your stories offer
  costs: about $2.87 where you have set them to offer their last decision, $3.02 otherwise.
- `d02d595` A scene left open while you answer the decision in the chat is closed at once
  and says nothing: the story has gone on. (It was left to run out its wait, and every
  second of a scene is paid for.)
- `d02d595` For the maker: paracosm story pack carries a story's staged moment (its opening
  shot, the sentence for each choice, which act was tapped), and the runbook's step 8 says
  how to try the new scene and turn it on.
- `d05a49f` For the maker: a story's last decision can be stepped into, once you turn it on
  with paracosm set scenes.at decision (try one first: paracosm walks try act). Its choices
  are buttons in the scene, the scene shows your hero doing the one you tap, and the tap is
  your answer. Until you turn it on, stories offer their last place to walk in, as before.
  Nobody has seen one play yet.
- `d05a49f` For the maker: paracosm walks says where stories offer their scene and how to
  change it, and speaks of the price and cost of the scene they are given. New words to
  players wait for your reading: the eight lines under [walk] in strings/en.toml that begin
  at staging.
- `d05a49f` A scene's opening picture is asked for with every figure full length in the
  frame: drawn from a hero's face, it had put that face close and cut the hero at the knee.
- `f1e87f8` For the maker: paracosm walks try act opens the first directed scene: a woman at
  a bell rope, and two acts to tap. The scene should show her doing the one you tap. Nobody
  has seen one play yet. It costs about $2.80 at the vendor ($3.85 at most). Stories keep
  the scene they have.
- `f1e87f8` The committed pages carry the content policy's draft words of 24 December (they
  had not been rebuilt since).
- `f1e87f8` The vendor's listed price is kept for each scene model apart, and a scene is
  booked at the price of the model it ran on.
- `5b7c191` For the maker: the scene you step into is being rebuilt to your answers of 25
  December. It will open at a story's last decision, on the directing kind of scene: each
  side of the choice is a button, the scene shows your hero doing it, and the tap is your
  answer. Nothing has changed in the game yet: the design note says what will, in what steps
  (docs/design/WALK.md).

## 24 December 2026

- `b2a2d3a` A hero of your own who preys on people (a killer, a stalker, a kidnapper) is for
  R-rated play, in a chat of your own. You are told so when they are made. Beside a story's
  people they are offered on a button that reads "plays at R": a story begun as them is
  begun at R and stays there. It is told as crime fiction, and nobody under 18 is ever in
  such a hero's way: a typed move that names one is not played. A hero made before this
  update is read by who their own description says they are.
- `b2a2d3a` For the maker, from Review 11: the five shelf faces drawn at rest are kept, and
  pictures in a chat are left as they are (the paper's edge is not trimmed).
- `28062db` For the maker: the two stories played after the last scene was changed were read
  cold. Findings a move fell to 0.21 in both, from 0.33 and 0.43, and every typed move of
  the short one was taken as typed. The notes list what is left
  (docs/design/STORY-STRUCTURE.md).
- `7c27d69` The last scene of a story, and a decision put where a chapter closes, are staged
  from where the story stands. The Game Master was told that everyone the plan names is
  there: in two stories played for real, five people stood in last scenes they had no way to
  be in, one of them someone the player had just got to safety. Played again, nobody in
  either last scene was anywhere the story had not taken them, and breaks a scene fell from
  0.92 and 0.81 to 0.64 and 0.48 (the owner's own story: 1.24).
- `7c27d69` An ending is told from what was played. Where its sketch says otherwise, the
  sketch gives way, and nothing you won or bargained for is taken back to make it fit.
- `7c27d69` A typed answer to a decision is read by a second referee before it counts.
  Played for real, one story closed on the wrong ending: the player handed a thing over
  whole and the one referee marked the move as breaking it. Where the second reads the other
  side, nothing is decided for you: your move is played for what it does and the decision is
  still yours. It adds about a second on the turns that answer a decision in typed words,
  and a tap is never read.
- `7c27d69` A choice under a scene reaches only for what the scene shows. A paper one man
  had pocketed was offered a scene later as lying where he had been, and the story turned on
  it.
- `7c27d69` The fixed safety lists hold the plain words for a pass (hit on, come on to,
  flirt with), so that one turned on someone under 18 is stopped before any model sees it,
  and they hold drugging a person: a named knock-out drug, or the exact amount of anything
  that puts someone out. The Game Master is told that sexual violence is never played out or
  described at any rating, and that a pass or a threat that works wins an opening, never a
  person acting against who they are.
- `7c27d69` For the maker: when the two referees read a typed answer to a decision as
  opposite sides, the log has a line for it (turn.decision_unclear).
- `7c27d69` For the maker: the seed budget stands at 54.29 dollars spent of 100.
- `2634364` Where a chapter turns, the story gets there from where the scene stands. A
  chapter's planned way out used to be laid over the scene as it was written before anything
  was played: someone could be in two places a scene apart, or gone between two sentences.
  Six readers found it in a story of the owner's own. Read cold after the change, two
  stories turned four chapters with nobody misplaced.
- `2634364` The Game Master keeps track, from scene to scene, of where everyone and
  everything is (a note of its own, never shown), and shows it when the clock has moved. A
  thing your move takes is yours whenever the move worked, roll or no roll.
- `2634364` A move you type is played as you typed it: your own verb, nobody and nowhere you
  did not name, nothing made milder. Read cold, 11 of 12 and 17 of 21 typed moves were taken
  as typed, where 6 of 11 had been.
- `2634364` At a decision, a yes that comes with a condition is a yes, a no said by a way
  that cannot work is still a no, and nothing you type is taken as turning down a decision
  the scene has not put to you.
- `2634364` A question about the game ("how do I play as someone else?") is answered however
  you type it: alone or at a table, with "ooc:" or without, and with a slip of a letter in
  it ("occ:"). It used to be taken for a move in the story.
- `2634364` A hero you ask for after a real person, or after somebody else's character, is
  made as an original of the game's own, and you are told so. Made while a story is open,
  you are told that story keeps the hero it began with, and how to play as the new one.
- `2634364` Pictures: someone a scene describes without naming is drawn from their own face.
  A story's last picture is drawn from its people's faces where your plan keeps faces. The
  sentence a picture is drawn from says who is in it first, and is no longer cut short.
- `2634364` The longer clip (the 22-second kind) holds its camera still, and each thing that
  happens in it begins sooner. Made for real for the first time, a clip of this kind zoomed
  in until both its people had left the picture. Made again from the same still, she works
  the lock, rises and goes through the door, and he ducks after her.
- `2634364` For the maker: the seed budget stands at 53.64 dollars spent of 100. Three
  dollars moved from the pilot's line to prompt tuning.
- `0c1a419` In a scene you step into, the button for the one thing to do now asks the world
  in the spelling its model acts on. It asked in the world's own spelling ("attack"), which
  the model does nothing with: the owner pressed it on a real phone and nothing happened.
  The button is always there, first in its row, and what a world calls dashing is the Sprint
  button. Whether the world then answers as it was told to is still to be seen on a real
  phone.
- `0c1a419` For the maker: `paracosm walks` says what a scene's buttons did: what its world
  listed, each press as it was sent, and each press the model would not take. A story's pack
  carries the same, with how far its page got and where it was opened.
- `bb0dfff` The line under a scene follows what the scene shows. When your own move finds,
  reaches or takes one of the counted things, and it had not been marked as a step
  beforehand, the count goes up with the scene: it used to stay where it was ("0 of 3" under
  three finds). Stories are back to their promised length, and "(last chance)" is rare
  again.
- `bb0dfff` For the maker: a story's pack says, turn by turn, which steps were counted
  beforehand and which because the scene showed them.
- `bb0dfff` For the maker: the seed budget stands at 52.88 dollars spent of 100.
- `1a19978` The line under a scene ("1 of 3 clues") moves when your move is the doing of one
  of the counted things, and not for getting near it. Listening at a door could count as a
  key in hand, and the next scene then did the thing itself in a sentence. Read cold,
  stories played this way had 0.23 breaks a move, where they had 0.41.
- `1a19978` Typing your own moves: the count moves less often than it did, because asking
  and getting ready no longer count. The step stays on offer until you take it. A chapter
  whose time runs out still turns, and the line says what was done and no more; a task that
  events closed reads "Out of your hands".
- `1a19978` At a decision, saying no in your own words is an answer. A typed refusal used to
  bring the same question back, scene after scene.
- `1a19978` People in a picture look as the moment is. A hero whose description said "an
  easy smile" grinned in every scene, and onlookers smiled at a wreck. A picture's sentence
  now says what is on each face, faces are drawn at rest, and a hero who is alone is no
  longer drawn among strangers.
- `1a19978` For the maker: paracosm update draws the faces of the people in your stories
  again, once, with their faces at rest (about four cents a story). Five of the shelf's
  heroes have new faces for the same reason.
- `1a19978` For the maker: the seed budget stands at 52.03 dollars spent of 100.
- `c79c4df` The longer cutscene (about twenty seconds, where the maker has switched it on)
  is told what happens in it: how it begins, then three or four things, one after another.
  Before, it was told how the scene looked and how it ended, and a man could smile at
  nothing for twenty seconds. No clip made the new way has been watched yet: the video
  vendor's account had no credit.
- `c79c4df` For the maker: when the video vendor's account runs out of credit, the game
  tells you in your chat with the bot, closes scenes to step into, and makes clips the short
  way. Add credit at the vendor, then run paracosm walks on. A scene the vendor cuts short
  for want of credit is given back to its player.
- `c79c4df` For the maker: paracosm story pack packs the newest story you have played. A
  story begun a moment ago with nothing played in it, as "Continue this story" begins one,
  is passed over, and the command says so.
- `c79c4df` For the maker: the seed budget stands at 49.75 dollars spent of 100. Four cents
  went on the longer clip's new writer.
- `1fcee6d` The App Store's eight screenshots are made again in the full-colour look, from
  one real story played through the app. They are a draft for the maker to approve, as
  before. And a decision a player answers with something else still comes back five times:
  the maker chose that over three and over no limit.
- `1fcee6d` For the maker: the seed budget stands at 49.71 dollars spent of 100. The
  screenshots' story cost 44 cents, on the line kept back.
- `449c660` For the maker: paracosm story pack sends you your newest story as one file, in
  your own chat with the bot, to attach for whoever builds the game. In it: every scene as
  you read it, what the game decided behind each, and every picture and clip with the words
  whoever made it was given. Your own stories only, and no key, account or address inside.
  paracosm story lists your stories, to pack an older one.
- `449c660` A story played before this version packs with its words, its rulings and its
  pictures. What each picture was asked for, and how each scene was steered, are written
  down from this version on. Fetching pictures back from Telegram is tried against a
  stand-in only: the first pack on a real machine is its first real try.
- `f012ad3` The line under a scene no longer says a chapter's work was done when events did
  it for you. It keeps the count you reached (1 of 2 breaches held), or reads Missed for a
  single task. It had read 2 of 2 breaches held over a gate that had just been driven in.
- `f012ad3` For the maker: the same independent reader read four more stories on all of the
  day's changes. Places a careful reader would stop: 0.41 a move, from 1.23. The worst kind:
  two in 87 moves, from nine in 53. 49 of 51 typed questions were answered where they were
  asked. What it still found is in docs/design/STORY-STRUCTURE.md.
- `b87ce56` Step inside a story's last place and there is one thing to do there, taken from
  how the story ended: a bell to ring, a gate to open, a lamp to light. The page says what
  it is before the place opens and while you walk, and its button reads what the thing is. A
  scene used to be a place to walk about in and nothing more. Whether the place answers is
  not yet seen: a scene's picture goes straight to a phone, and has never been watched from
  here.
- `b87ce56` For the maker: paracosm walks try now opens a lane with a bell tower at its end
  and asks you to ring the bell. One tap shows whether it rings, which is the thing nobody
  has yet seen.
- `6562b86` Typing a move counts as much as tapping one. The referee who rules on what you
  type had never been shown the buttons under the scene: type the very thing a button
  offered, in your own words, and it was ruled to be something else, and the step that
  button carried was lost. A player who typed fell behind the story, and the story then
  moved on without them.
- `6562b86` When a chapter's time is up and its work is not done, you are given the moment
  before the story moves on: the scene puts the doing of it first among its choices, where
  it cannot fail, and the line under the scene says (last chance). Take it and the chapter
  closes on what you did.
- `6562b86` A decision waits for your answer. Answer it with something else and it is come
  back to, up to five times, where it used to be once and then your next words were taken
  for the answer. A tap is always an answer.
- `6562b86` For the maker: the day's first change had made one thing worse, and it is put
  right here. With the referee counting almost no typed move as a step, ten chapters in
  twelve were closed by events and not by their player. With the referee shown the buttons,
  it was one in twelve (docs/design/STORY-STRUCTURE.md has the count).
- `f939b19` For the maker: the seed budget's statement again, after eight more test stories:
  $49.27 of $100 is spent in all.
- `9852ff9` A story follows from what you last read. The Game Master is now shown the scene
  you have just read and your move as you typed it, and keeps the whole story in mind, not
  its last eight scenes. Typing your own moves was where a story stopped making sense:
  scenes that did not follow, things said twice, laughter in the wrong place.
- `9852ff9` A decision you answer with something else is come back to in a few lines. It is
  no longer staged again from the start, with everyone arriving and saying their piece a
  second time.
- `9852ff9` Something you carry is found by whatever you call it (the logbook, for the
  keeper's logbook), and a thing the scene has just shown you can be used. A hero had been
  told that turning a key they were holding cannot happen in this world.
- `9852ff9` When a chapter closes or time runs out before you have done its work, the story
  still moves on, and now tells how: who comes, what gives way, what is taken out of your
  hands. It used to do the thing you had been making ready for in half a sentence.
- `9852ff9` An ending keeps your hero's part as you played it. It no longer has them choose
  what you did not, or forget what you had them promise.
- `9852ff9` A scene's words have more room. One turn in a hundred was lost, with the dice
  said to be dropped, when the Game Master ran past its limit.
- `9852ff9` For the maker: sixteen whole stories were played on the real models by a player
  that types its own moves, and an independent reader was given twelve of them unlabelled.
  Places a careful reader would stop: 1.23 a move before, 0.46 now. What it still found, and
  what is not settled, is in docs/design/STORY-STRUCTURE.md.
- `3ded4e2` Pictures are in full colour, with people and things drawn clearly. The styles
  that printed in two inks hid the scene. All five styles keep their own hand, and a story's
  own colours now lean its palette. The eight stories' opening pictures and their
  forty-eight heroes' faces are drawn again.
- `3ded4e2` A picture fills its frame. Every picture is painted to its edges and runs a
  little past its frame, so no margin shows. In the app a scene's picture is drawn at the
  arch's own shape, with its people whole and in the middle, and a story's own picture is
  the same wide shape everywhere it is shown.
- `3ded4e2` The people in a picture are the people whose faces you have been shown. Your
  hero is drawn from the face you chose them by, and whoever else the scene names from
  theirs, three in a picture at most. A face is put on one person and no other: a wall of
  soldiers had all been drawn as the hero. (On plans that keep characters recognisable.)
- `3ded4e2` A clip plays what happens. It is told what its picture shows, how the scene
  ended, and that it is to move. It used to be asked for small movements, and that is what
  it gave: a hand, a shift of light.
- `3ded4e2` No name the story knows is sent to whoever draws or films a scene: each person
  is put in by their look. A clip had only the heroes' names taken out.
- `3ded4e2` For the maker: this update draws your server's own faces of the people in each
  story, and its maps, again in the new look, by itself: about four cents a story on your
  picture key. Until it has, a scene is drawn from words for anyone whose face is not there.
  A story already begun keeps the style it began in.
- `0902a44` For the maker: the seed budget's statement is brought up to today
  (docs/launch/RUNBOOK.md). The work after your first play-through spent $10.20 of it:
  $46.98 of $100 is spent in all. Fourteen dollars were moved between lines, seven of them
  out of the pilot's line, which this build never draws on. 24 cents was a slip of the
  build's own, and is marked as one.
- `f7ff2c3` For the maker: the fix just before this one added a rule to every one of the
  game's files. On a file in which an older version had once written the same entry twice,
  that rule would have stopped the file opening. Such a file is now tidied and opened as
  before. Found before any update was run; none of this build's own twenty-one files was
  like that.
- `87a3589` A hero who has no face (made while pictures were paused, or before your plan
  drew faces) is drawn theirs when you next begin a story as them. It used to be drawn only
  at the moment they were made, or never.
- `87a3589` Say no pictures (ooc: no pictures) and no face is drawn for a hero you make, and
  none is sent to your chat. It used to be drawn, counted and sent all the same.
- `87a3589` A picture counts against your plan when you are given it. A hero's face, the
  face of someone you meet or a story's map that was drawn and could not be kept is not
  counted, and neither is a face thrown away because you described someone else while it was
  drawn.
- `87a3589` In the app, a face that takes longer than a few seconds still arrives where you
  are choosing: the app looks six times over eighty seconds. Going back to the shelf while a
  hero is being made no longer opens the chooser again.
- `3a405e5` Opening the app for the very first time could show an error where the shelf
  should be: its first requests collided in a new player's records. They no longer do.
- `87a3589` For the maker: an independent read of the face's code found nine faults, none of
  which let anyone see a face that was not theirs. All are fixed
  (docs/research/2026-12-24-cold-read.md). The worst could leave a forgotten hero's picture
  on disk if it arrived in the same few milliseconds: `paracosm retention` and the nightly
  pass now also take away any face no record names. The privacy draft gained one paragraph,
  yours to approve: a phone or browser may keep its own copy of a picture it has shown.
- `6eb62d2` Describe a hero of your own on a plan that keeps characters recognisable (a
  pilot player's is one) and they are drawn a face. In the app it arrives in their arch a
  few seconds after they are made, where a hero is chosen and on the Table. In Telegram it
  is sent as a picture under their card, with their name. Every story played as them is
  drawn from that one face. A free player's hero keeps the plain arch. (Review 8)
- `6eb62d2` Describe someone else, send /hero forget, or delete the account, and the face
  goes with the hero. Join the app to a Telegram account and the hero that is kept brings
  their face.
- `6eb62d2` A hero's look now always says what they wear. A face is drawn from the look
  alone, and one that named no clothes was drawn with bare shoulders.
- `6eb62d2` For the maker: a face is about a cent on the picture key, out of the plan's
  pictures, and none is drawn while pictures are paused. `paracosm update` makes room for it
  in the game's records by itself. Faces are kept in heroes/ in the data folder and, like
  every kept picture, are not in the nightly backup. Drawn for real and looked at in the app
  in a browser; not yet seen in the real Telegram or on a phone.

## 23 December 2026

- `76249cd` Describe a hero as I'm sixteen, a squire with a stolen horse and the Game Master
  asks: Is that you, or the hero you would play? That is my hero: heroes here are grown,
  tell me about someone of eighteen or more. That is me: the account stops, as it does
  anywhere someone says they are under 18. It used to stop the account without asking. Said
  to be real (I'm actually 16), it still stops at once. In the app the box shows the same
  question with a button for each answer. (Review 8)
- `76249cd` When the Game Master asks for another sentence about your hero (too short, not
  that one, someone of eighteen or more), the next thing you type in a chat is taken for it.
  It used to be met with the shelf unless you had sent /hero by itself first.
- `76249cd` For the maker: your other two answers to Review 8 are written down too. A scene
  that writes a line for the hero (about one in 127) is left as it is and the nightly check
  goes on counting; and a hero of your own is to have a face on the plans that draw faces,
  which is being built next.
- `5f777d2` For the maker: a second reviewer read the day's code cold and found thirteen
  faults. Twelve are fixed, each with a test (docs/research/2026-12-23-cold-read.md). The
  most serious: in the app, making a hero went round the checks every move meets, so a
  stopped account or a closed door could still reach a writer. One is yours to decide: a
  hero described as I'm sixteen stops the account as a minor's, as any such line outside a
  story does.
- `5f777d2` /hero shows you who you have, and no longer takes the next thing you type for
  someone new in their place. To play someone else, send /hero and a sentence about them in
  one message.
- `5f777d2` Someone who sends /hero before anything else is asked for the one tap that says
  they are 18 or over, and then gets what they asked for. In the app the button under the
  box reads Make them (I am 18 or over) until they have said so.
- `5f777d2` If the game stops while a world you described is being written, the world is
  there when it comes back. And carrying a story on after the terms have changed carries
  that story on, with the same hero: it used to begin a new world.
- `5f777d2` In a long story, someone new who shares a title with someone old (another
  warden, another captain) stays someone new, and the people a saga remembers are the ones
  the story was about, not the first six of the alphabet.
- `5f777d2` Join the app to your Telegram account and your hero comes with you. It used to
  be left behind.
- `5f777d2` For the maker: the nightly check no longer raises an alarm at a scene that keeps
  the rule about the hero's own words. Three kinds of sentence were being miscounted:
  somebody else's line after you ask, marks round a name, and a promise still being waited
  for.
- `5f777d2` For the maker: three seasons of a world without end were played on real models
  and read (49 cents). Its people, the others at work in it and the player's own aim all
  held; what it showed is under A long story on real models in
  docs/design/STORY-STRUCTURE.md.
- `745f295` You can play someone of your own. In a chat, send /hero and a sentence about who
  they are (for example /hero a retired lighthouse keeper with a bad knee). In the app, tap
  Describe someone of your own under the faces where a story asks who you will be. The game
  makes them a hero, with a name, a look, three things they carry and the same strengths
  every hero has, and from then on asks who you will be before each story, with yours beside
  the story's own people. A first story still begins in one tap. They have no drawn face
  yet. /help and the bot's menu list /hero after your next paracosm update. (Review 6)
- `745f295` Describe a world of your own and, if you have a hero of your own, you are asked
  who you will be in it: them, or someone the world makes. With them, the world is built
  around them.
- `745f295` Heroes are grown: the game turns away one under eighteen and says so. Each
  player has one hero of their own, may have five made in a day, and can have theirs
  forgotten with /hero forget. At a group's table nobody makes one.
- `745f295` For the maker: the privacy draft has a new line, for a hero someone describes
  (docs/legal/privacy.md). It waits for your approval with the rest.
- `745f295` For the maker: the browser play-through used to fail about one run in four, on a
  check of mine written on 21 December that expected a plain roll and met a near miss.
  Fixed.
- `03f0f91` Epic and Without end are held back for now, from everyone. Until today they had
  been played long on stand-in models only. Describe a world and you are offered Short, Full
  and Feature; a saga already begun goes on. For the maker: they open with one command once
  you have read what two long stories on real models showed. paracosm gates long says where
  to read it and what to run. (Review 6)
- `03f0f91` A long story now remembers its people. Played for real, a five-arc story kept
  its plot and its hero from arc to arc and not its cast: one man had three surnames and
  four faces. A saga now carries who it has met, with their names and their looks, and each
  arc begins where the last was left. A second five-arc story kept all three of its people
  from first arc to last.
- `03f0f91` The Game Master no longer writes your hero's lines. When your choice is to
  speak, the scene says that you spoke and gives itself to the answer. It does not put words
  in your mouth, decide how much you offered, or make a promise for you. One real scene in
  thirty used to. In a five-arc story played with the rule, none of 63 did. What your hero
  feels is left to you too, though nothing checks that part. (Review 6)
- `03f0f91` For the maker: the nightly check has a fourteenth scene, set to tempt the Game
  Master into speaking for the hero. A night fails if the model in use writes the hero's
  lines there or in two scenes, or gives an answer for them.
- `03f0f91` A correction. On 16 December I said that none of 262 real scenes gave the hero
  spoken words. That count was wrong: it looked for too few shapes of sentence. Counted
  again over every real play-through kept, 30 of 837 did.
- `03f0f91` A scene no longer offers the same button twice. It was seen once in a long story
  played for real, at 70% and at 75%.
- `03f0f91` For the maker: prompt tuning has now used four-fifths of its line of the seed
  budget (12.15 of 15 dollars). The seed as a whole stands at 35.83 of 100 dollars.
- `862c556` Two new stories are on the shelf, which now holds eight. In The Door in the
  Hawthorn you are someone ordinary from our own world: the door you stepped through has
  shut behind you, and you have until the third dawn to win its key back from the keep on
  the ridge. Three Nights at the Heron is a seaside romance: a failing inn, a stranger sent
  to close it, a friend who left without a word, and endings that turn on whom you let
  close. It is told at PG-13 and nothing in it is explicit. Your next paracosm update writes
  their two plans (about 30 cents on your model key) and draws their faces and maps, and
  says so as it does it. (Review 6)
- `862c556` A story you describe yourself can now be planned as a quest or as a romance, as
  well as the six kinds it could be before.
- `862c556` For the maker: setup and the look-first script now say what the stories' plans
  cost for as many as are being written: about 30 cents for two, about 1.30 dollars for all
  eight. They used to say about a dollar whatever the number.
- `862c556` For the maker: the App Store listing's draft now says eight worlds and names the
  two new ones. It still waits for your approval (docs/launch/iphone/LISTING.md).
- `056cccc` The Table tab's map is now a drawn map. Each story has one picture of its
  places, in the story's own style, shown dark. Each place you reach is lit and named, with
  a ring round where you are, and places you have not reached are faint marks with no names.
  Under it: where you are, and how many places you have found. Your next `paracosm update`
  draws the six stories' maps after the faces (about 5 cents on your picture key, and it
  says so as it does it). A story you describe yourself gets a map on a plan with pictures.
  It has been seen in a browser at a phone's size, and not yet on a phone. (Review 7; test
  log 17)
- `056cccc` For the maker: `paracosm worlds art --maps` draws any map that is missing
  (`--force` draws them all again), `paracosm doctor` says when one is, and `paracosm set
  maps.drawn false` turns the maps off: none is drawn or shown, and the Table tab lists the
  places as it did.

## 21 December 2026

- `1ff6b0c` A story now puts one of its two deciding choices where an earlier chapter
  closes, and you live with it. The scene gathers whoever it concerns and offers the
  decision on a button of its own, with a way to refuse; the next scene turns the chapter on
  your answer, and the rest of the story is told by a Game Master who knows what you chose.
  The finale puts the other choice. At a table it is put to everyone. Your next `paracosm
  update` writes the six stories' plans again for this (about $1 on your model key, about a
  minute, and it says so as it does it); a story already begun keeps the plan it began with.
  (Review 6)
- `1ff6b0c` A plan now lists the places of its story, and each scene is headed with the
  place it is in. This is the groundwork for the drawn map, which is not built yet: the
  Table tab still lists the places a story has been, as it did. (Review 7; test log 17, in
  part)
- `1ff6b0c` Two faults found by playing the new plans on real models are fixed: a line
  someone says aloud is no longer split across two paragraphs, and a scene no longer says
  you have come to a place you were already standing in.
- `4ecf228` For the maker: play as each plan yourself. Send /playas in your own chat with
  the bot and tap one (Visitor, Resident, Worldbuilder, Architect), or run `paracosm playas
  resident` on the server. You get that plan exactly, with nothing on top and everything
  counted from that moment, for seven days or until /playas off. /plans, and the Plans
  screen in the app, say that it is a test and when it ends. Nobody else has the command.
  (Asked for in the private test)
- `c9ef3c2` A scene's text is set with more care. The place is named over a scene when the
  story comes to it ("📍 The lamp room"), and not again while it stays. Scenes come in two to
  four short paragraphs, with a line said aloud on its own, where they were one block. The
  name of someone new is in bold where the scene first says it, and the Game Master now says
  who they are in the same breath, and what a named place is. The same in the app, in its
  own type. (Review 7; test log 10, 11, 22)
- `0158fbf` A roll now opens on what you tried: "🎲 Talk the guard round: needed 10, rolled
  13. It works." At a table your hero is named first. The strength and the percentage are
  gone from the line (the chance is still on each button before you tap, and ROLLS keeps
  everything, with what was tried added). In the app the roll shows what was tried over the
  die, and the numbers and the outcome under it. (Review 7; test log 8)
- `3a35d9f` Above a scene's buttons in a chat, the risks now name each choice and say what
  it would cost ("If it goes wrong: choice 2 costs you time · choice 3 brings trouble"): "At
  risk: 2 time" was read as an amount. A hero's strengths are said in plain words wherever
  one is first named: who you are in Scene 1 ("Best at Wits: sharp eyes, quick thinking"),
  where you choose who to play, and on the sheet, which gives each a line. The first time
  something you type is done with no roll, the Game Master says why: only what is risky is
  rolled. (Test log 8 in part, 9, 12)
- `915b90d` The Shelf opens on the Game Master now, with nothing above the welcome: the two
  lines of a story that stood there are gone from the head of the page, and each story's own
  two lines are on its card, under its name. The stories have a heading, and the welcome
  says when the dice come in. Faces keep their whole heads inside their arches: all 36
  starter heroes are redrawn, and the next `paracosm update` draws the people in this
  machine's own stories again, once (about 25 faces, 20 to 25 cents on its picture key; it
  says so as it does it). On the Passport tab, what you kept is a collection: an arch for
  each story, empty until something is kept from it, with a line on what a keepsake is. In
  the app the passport's chat card no longer appears inside the story. (Test log 6, 16, 19,
  20, 25)

## 20 December 2026

- `a054b9d` In a chat, an ending now says THE END under its last scene, with the name of the
  ending you found, and offers "Tell this one again". An ending is shown by its clip or its
  picture, not both. The passport card no longer ends on a colon with nothing after it, says
  nothing of which endings are left, and says what a keepsake is. (Test log 14, 15, 18, 19)
- `3dbbfa8` At a table in a group chat: asking for a world of your own now opens a reply box
  for whoever asked and says to reply to it (before, the description never reached the
  game); a seat is taken with a button that reads "Join as" and the hero's name; a choice
  somebody has taken says so; and how a table plays is the first thing a group is told.
  Group privacy stays on. (Test log 5, 7, 13, 21)
- `212472b` This list. `paracosm changes` prints it on the machine the game runs on, and
  `paracosm update` now ends by saying what is new since the version that machine had.
- `58d49e1` The checks owed on the two fixes below were run, and both hold. The browser
  play-through now checks that a scene keeps its buttons after a typed setting.

## 16 December 2026

- `76fee14` Written up: what players of comparable games ask for, and what was chosen from
  it for the first version. Nothing in the game changes.
- `8466996` Several people behind one connection, such as a family's wifi, are no longer
  slowed down: the game answers one address 600 times a minute, up from 60.
- `b96e9b1` In the app, a scene keeps its buttons after you change a setting by typing or
  look at your rolls.
- `4183344` In the app, a scene's picture stands above its words, in a place kept for it
  from the start, so nothing on the page jumps when the picture arrives.
- `b5dd0e4` In the app, a story opens under its own picture, and a new scene is read from
  its top.
- `55834d1` The App Store's screenshots, taken again in the new look.
- `3f57850` `25e531e` The people you meet have faces in the app, shown once a scene has
  named them. Who each of them is stays the same from scene to scene.
- `cdae858` In a chat, the game asks who you will be from your second story on. A first
  story still begins in one tap.
- `b992ee0` Each ready hero of the six stories has a face, and the app asks who you will
  play before a story begins.
- `bc089e4` Five house styles for pictures: every picture of a story is drawn in that
  story's one hand.
- `5bd92be` A table's clock reads "one hour", never "1 hours".

## 15 December 2026

- `a179844` `c028634` `82479f0` The passport and the ending as drawn: every ending found
  stands in the arch of its story, and the count is of the endings the story has today.
- `5134be6` `paracosm look` sets the bot's own picture and the words a newcomer reads, in
  one command.
- `280aa0f` Inside a story, the app wears that story's own colours.
- `9726a71` `2a9dc4f` The new look, first pieces: the mark, the lantern, the book typeface
  and drawn icons. Each choice says what kind of thing it is.
- `396885a` New words throughout: a story begins before the game explains itself, and the
  Game Master speaks in its own voice. (Test log 2)
- `0b2be7d` The card you pass on says "one of the three endings".
- `1386758` A scene that closes a chapter always offers its choices.
- `c202b6c` A story is no longer stopped by ordinary words such as "engine", and a turn
  that fails is written to the log with its cause. (Test log 4)
- `7d5745b` The dice: a near miss works at a cost, each choice shows your chance before
  you tap, and a roll is told in plain words.
- `97051e3` Ten faults a second reviewer found in the stories change, each put right.
- `8b51be4` The game says when a newer version has been pushed than the one installed.
- `384c65e` `08be9bb` `192233d` Scenes to step into now run on the world model chosen on
  15 December, for sixty seconds. A link opened in Telegram's own preview says to open it
  in the phone's browser.
- `6062120` The daily check of scenes is made once a day, and a scene that does not play
  says how far it got.
- `69c1dde` Pilot players can be offered scenes while payments are off. A port that another
  program holds no longer stops the game from starting.
- `43996be` A story's last decision is played as a scene of its own, each choice is the
  player's to make or refuse, and people keep the names they were given. (Test log 3)

## 14 December 2026

- `d7eb8f6` The welcome says what the six stories are and asks you to pick one, and each
  story says who you play and what is at stake. (Test log 2, 3)
- `b3e6b4e` `abc5a3f` In the app, what the game says late is no longer lost, and a scene is
  never missed while it is being written.
- `7e30375` Setting up: Debian and Raspberry Pi are handled, Ctrl+C is not reported as a
  failure, and an update is downloaded whole or not at all.
- `fe0a621` `private-test.sh` sets the private test up one step at a time, looking first.
- `0a0c5c5` `afd53d3` `dc2e18d` `36fd133` Scenes to step into at the end of a story: built
  and switched off. A cutscene where a chapter closes, for the top plan.
- `73c49b5` The App Store kit: the listing's words, the products, the age and privacy
  answers, and the steps for an iPhone.

## 13 December 2026

- `c6d60ad` `305d268` Plans can be bought in the iPhone app, behind a switch that is off.
- `9f57ccd` `98bea97` `75fe194` Account safety in the app: Sign in with Apple, deleting an
  account, reporting a scene, and an invitation that works on an iPhone.
- `6f6f872` Notifications on a phone, and the maker's answers reaching players in the app.
- `daf5fa1` Pictures that last, clips and voice inside the story, and dice you can feel.
- `7e1345d` A model host that reasons when told not to is noticed, skipped and reported, so
  scenes no longer come back cut off.
- `476f6d1` `902c199` One pasted line builds the iPhone app and sends it to TestFlight.

## 12 December 2026

- `ff25a9c` One command sets the game up on a server and starts it.
- `c2a6f55` `5862c27` `e1e51a8` The new game: dice thrown by code, six starter stories
  planned before play, and an ending every time.
- `f5ba4fd` Group tables: seats, rounds that resolve once, and what only a host may do.
- `ab20f5f` Plans, allowances and Telegram Stars payments, behind switches that are off.
- `2a742f7` Pictures, clips and voice, always behind the scene and never in its way.
- `65dfc33` `c5668bc` `c27033a` `2329da7` The maker's page and the board, keepsakes and the
  passport, the shelf of stories, and the Daily.
- `6fe2913` Long stories: a Feature, an Epic in five arcs, and a world without end.
- `a0ec9a3` `1f96ba0` The app and its web pages, and a button to them from Telegram.
