# What players of comparable games ask for, and what it changes here (16 Dec 2026)

The maker asked whether the market research had found anything, in the game's mechanics or
its content, to take into the first version. This is what was read, what was checked in
our own game against it, and what the maker chose. **Nothing chosen here is built yet:**
work is paused until the week of 21 December.

Read on 15 and 16 December through web search: players' forums, reviews, the makers' own
pages and comparison articles. Several of those articles are written by competitors, who
are not neutral. Nobody who has played Paracosm was asked. The pilot is where this is
tested.

## What comes up again and again

| What players say or expect | Where it was read | Where this game stands |
| --- | --- | --- |
| The game forgets. The first complaint of the genre | The market leader's own survey: better memory "was the top requested feature", wanted by 78%. Forum threads titled "the AI doesnt remember even the last thing I said" and "Memory system is Bad" | State is kept by code, not by the chat, and short and full-length stories stay inside what a model holds. Long forms are the open question: see "Checked here" |
| Stories repeat, do not move, and never end | Forum threads on repetition and on how to end a story at all | Planned before play, chapters with a limit of turns, a world that pushes after two turns with nothing gained, an ending every time |
| Nothing can go wrong | "Is there a way to make the AI give consequences or let the player fail?" A design review of Hidden Door at its launch: "can I finally fail? Nope!" | Dice in code. About three rolls in ten fail, and a near miss works at a cost |
| The dice are the model's to fudge; say you own a thing and you do | Comparison articles now test for both by name ("Does the AI cheat on dice?") | Rolled by code with the chance shown before the tap, and every roll kept. Declaring a thing true is ruled impossible and never rolled |
| Paying by the message | A competitor's review of Everweave: "every clarification you type costs you story", "glitched turns still cost a message" | A free player is counted in stories. A question takes none of a story's turns, and a turn is counted only once it has been shown |
| The AI speaks, decides or feels for the player | A loud complaint across AI roleplay; the market leader advertises a model that "takes over your character less often" | Nearly clean today, and held by nothing: see "Checked here" |
| You make your hero first, and may keep them | Every comparable game opens with it; one carries a hero from adventure to adventure | Six ready heroes a story. A hero of one's own was left for after launch on 16 Dec, and brought back by this reading |
| The stories people come for | Most played in AI story games: sword-and-sorcery quests and "you wake in another world". In scripted story apps romance leads, with a mostly female audience | None of the three is on the shelf: a heist, a last stand, a desert journey, a mystery, a rescue and a ghost story |
| Choices that turn out to matter | Advice from interactive-fiction writers: a choice must show what it changed; choosing how you reach an ending, and not which, feels like no choice | The ending is decided in the last scene only: see "Checked here" |
| Reasons to come back | Standing with each person met, shown as it changes; levels; companions | The passport and one keepsake. Left for after launch |

## Checked here, 16 Dec

- **Endings.** In all six plans on this machine a story has three endings, picked by two
  decisions, and both are put in the finale. Nothing done before the finale changes which
  ending is reached. A finished story cannot be branched, so another ending is a whole
  replay of the same plot.
- **The hero's own voice.** In 262 scenes from this machine's real play-throughs, none gave
  the hero spoken words and none decided for them. Eleven (4%) told the hero what they
  feel or know. The narrator's instructions have no rule about it, and the nightly check
  has no scene for it.
  *Corrected on 23 Dec:* the first of those counts was wrong. It looked for too few
  shapes of sentence. Counted again over every real play-through kept, 30 of 837 scenes
  (3.6%) wrote a line for the hero. See "The hero is the player's" in
  `docs/design/STORY-STRUCTURE.md`.
- **Long forms.** Epic and Infinite have been played long on stand-in models only. Of the
  real models, one change of arc and one set of factions were asked (12 Dec). Nothing in
  the launch's gates holds their sale until a long campaign has been read.
- **What is counted.** A typed question does not advance a story's turns
  (`game/pacing.py`), and a turn is counted against a plan only once it has been shown
  (`core/engine.py`).

## What the maker chose, 16 Dec

| Question | Choice |
| --- | --- |
| Endings decided only in the last scene | **An earlier choice only.** One of the two deciding choices moves to the close of an earlier chapter. No way back into a finished story |
| The shelf | **Two new stories:** a doorway quest (someone ordinary steps through a door into a sword-and-sorcery world) and one whose endings turn on a romance, at the default rating with nothing explicit |
| The hero's own voice | **A rule and a check:** the Game Master never gives the hero words, decisions or feelings; a fixed scene in the nightly check watches it |
| Long forms | **They wait:** Epic and Infinite are not offered until one long campaign has been played on real models and read for forgetting |
| A hero of one's own | **Brought forward:** one sentence becomes a hero to play in any story. A first story still begins in one tap. `BRAND.md`, `APP.md` and `COMMUNITY.md` still say it was left for after launch, and change when it is built |
| Standing with the people met | Not chosen. After launch |

Estimated then: about $1 on the maker's own key when the six plans are written again, and
about $8 of the seed budget for pictures, play-throughs and the long campaign.

## Pages read

Not every line above is tied to one page here. Quotes are as the pages gave them.

- https://www.reddit.com/r/AIDungeon/comments/1ivhg9n/dungeon_ais_memory_system_is_bad/
- https://www.reddit.com/r/AIDungeon/comments/1nl3efn/i_cant_use_this_anymore_the_ai_doesnt_remember/
- https://www.reddit.com/r/AIDungeon/comments/1o14m76/ai_dungeon_master_keeps_forgetting_the_story/
- https://www.reddit.com/r/AIDungeon/comments/1j6xcnk/im_suffering_so_much_with_repetition_at_ai/
- https://www.reddit.com/r/AIDungeon/comments/1ybhaqu/how_to_end_a_story/
- https://www.reddit.com/r/AIDungeon/comments/1ef5f92/is_there_a_way_to_make_the_ai_give_consequences/
- https://www.reddit.com/r/AIDungeon/comments/1wwid5p/features_ai_dungeon_could_borrow_from_similar_ai/
- https://www.reddit.com/r/friendsandfables/comments/1ol1d5r/everweave_vs_friends_and_fables_vs_ai_dungeon/
- https://dungeonsdeep.ai/blog/why-ai-game-masters-forget-your-campaign-and-how-dungeonsdeepai-doesnt
- https://dungeonsdeep.ai/blog/the-best-ai-game-masters-compared-in-2026
- https://help.voyage.io/faq/why-does-the-ai-forget-or-mix-things-up
- https://tableforge.gg/blog/best-ai-dungeon-master-2026
- https://tableforge.gg/blog/how-the-rules-engine-works
- https://www.isekaizero.ai/blog/everweave-review
- https://www.isekaizero.ai/blog/ai-dnd
- https://masterofdungeon.com/en/compare/ai-game-master
- By name, their addresses not kept: the market leader's post on its player survey; a
  design review of Hidden Door at its launch (August 2025); Hidden Door's own questions
  and answers; the pages of Friends & Fables and of the leader's newer game.
