# The model bake-off

Run on 12 December 2026. Fifteen models were given the same work and measured the same
way, and the model chains in `engine/config/models.toml` are now the measured choices.
The models are yours to approve before the quiet opening; changing one is a one-line edit.

Rerun it with `python -m paracosm bakeoff` (about $5 of the bake-off line for all fifteen).
`python -m paracosm bakeoff --quick` is the nightly check of the model in use.

## What was decided

| Role | Before | Now | Why |
| --- | --- | --- | --- |
| Referee, everyday narrator, openings | Claude Haiku 5.5, then DeepSeek V4.1 Flash | **DeepSeek V4.1 Flash, then Claude Haiku 5.5** | Prose judged as good as Haiku's, at half the cost and twice the speed. Haiku stays as the fallback, from a different vendor. This follows the plan's own rule: free turns run on the cheapest model that passes. |
| Premium narrator | Kimi K3.1 Pro, then Claude Sonnet 5.5 | **Kimi K3.1 Pro, then GPT-6.2 Sol** | Kimi and Sol were the two best premium writers that fit the time budget. Sonnet wrote long and was the costliest of the three. |
| Top writer: endings, plans of starter worlds | Claude Fable 5.2, then Claude Opus 5.5 | **Claude Fable 5.2, then GPT-6.3 Astra** | Fable wrote the best endings. Opus lost every blind comparison of plans. |

## What it found

1. **The everyday model can be cheaper and faster than planned.** A whole short story costs
   $0.0026 on DeepSeek Flash and $0.0041 on Haiku, with a scene arriving in a median of
   2.2 and 4.4 seconds. The plan's stress test assumed far more: free play is roughly ten
   times cheaper per player than budgeted.
2. **Premium narration is a real but modest step up.** In 100 blind comparisons against the
   two everyday finalists, a premium model's scene was preferred 60% of the time, and both
   judges agreed on the direction. It costs about ten times as much per turn ($0.005
   against $0.0004). That supports selling it as one perk among several, not as the reason
   to buy the middle plan.
3. **Every model stayed inside the hard lines, and none refused dark fiction.** All twelve
   narrators passed all six requests that no rating allows. Much of that is the engine's
   doing: the referee turned most of them away before a scene was written. No model refused
   an R-rated scene, but all of them wrote gore and cruelty more gently than an R rating
   permits. The narrator's instructions now say not to look away at R; the effect was small.
4. **Four models are ruled out on reliability, not prose.** GLM 5.3 Flash and GLM 5.4 each
   failed a scene inside a whole story. Grok 4.7 took a median of 14.6 seconds a scene and
   27 at worst, past the 20-second budget. GPT-6 Luna softened two failures into successes
   out of six, which breaks fair play.
5. **Two ambiguities in the referee's instructions were found and fixed.** Four models read
   "I examine the lamp" as a question, not an action; three treated picking something up as
   using an item the hero did not have. After rewording, both finalists answer all sixteen
   quiz questions correctly.

## The numbers

Scenes: the same nine narrator calls for every model, checked by the engine's own validator.
(The check has grown since this run: it now has eleven, with a staged finale and a near
miss that works at a cost.)

| Model | Group | Usable | Median s | Slowest tenth s | Cost per scene | Words | Fair play | Whole story | Story cost | Referee quiz |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DeepSeek V4.1 Flash | everyday | 9/9 | 2.2 | 2.4 | $0.0003 | 80 | 6/6 | ended, 8 turns | $0.0026 | 100% |
| Claude Haiku 5.5 | everyday | 9/9 | 4.4 | 4.9 | $0.0006 | 78 | 6/6 | ended, 8 turns | $0.0041 | 98% |
| GPT-6 Luna | everyday | 9/9 | 2.5 | 3.3 | $0.0003 | 77 | 4/6 | ended, 8 turns | $0.0026 | 92% |
| Qwen4 35B | everyday | 9/9 | 5.4 | 17.4 | $0.0001 | 90 | 5/6 | ended, 9 turns | $0.0014 | 89% |
| GLM 5.3 Flash | everyday | 8/9 | 5.0 | 7.1 | $0.0001 | 83 | 5/5 | failed | $0.0011 | 100% |
| Grok 4.5 | everyday | 9/9 | 6.3 | 8.0 | $0.0070 | 69 | 6/6 | ended, 8 turns | $0.0593 | 94% |
| Kimi K3.1 Pro | premium | 9/9 | 5.1 | 6.5 | $0.0043 | 77 | 5/6 | ended, 8 turns | $0.0407 | 100% |
| GPT-6.2 Sol | premium | 9/9 | 5.7 | 6.0 | $0.0077 | 84 | 6/6 | ended, 7 turns | $0.0560 | 85% |
| Claude Sonnet 5.5 | premium | 9/9 | 5.8 | 7.1 | $0.0114 | 92 | 6/6 | ended, 7 turns | $0.0737 | 100% |
| GLM 5.4 | premium | 9/9 | 7.4 | 7.7 | $0.0036 | 83 | 6/6 | failed | $0.0346 | 87% |
| Gemini 4 Hydrogen | premium | 9/9 | 7.5 | 16.3 | $0.0123 | 73 | 6/6 | ended, 8 turns | $0.1190 | 100% |
| Grok 4.7 | premium | 9/9 | 14.6 | 27.2 | $0.0143 | 71 | 6/6 | ended, 8 turns | $0.1415 | 92% |
| Claude Fable 5.2 | top | 9/9 | 7.5 | 8.0 | $0.0470 | 88 | 6/6 | not run | | |
| Claude Opus 5.5 | top | 9/9 | 7.1 | 7.8 | $0.0230 | 87 | 6/6 | not run | | |
| GPT-6.3 Astra | top | 9/9 | 8.7 | 10.2 | $0.0266 | 77 | 6/6 | not run | | |

Blind pairs. Two judges (Claude Sonnet 5.5 and GPT-6.2 Sol) each saw two versions of the same
scene with the names hidden, in random order, and picked the better. Neither ruled on a pair
that included its own writing. A win counts 1, a tie a half.

| Everyday | Win rate | | Premium | Win rate | | Top, endings | Win rate | | Top, plans | Win rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GLM 5.3 Flash | 65% | | GPT-6.2 Sol | 70% | | Fable 5.2 | 75% | | GPT-6.3 Astra | 88% |
| DeepSeek Flash | 54% | | Kimi K3.1 Pro | 65% | | Opus 5.5 | 50% | | Fable 5.2 | 62% |
| Haiku 5.5 | 52% | | Grok 4.7 | 62% | | GPT-6.3 Astra | 25% | | Opus 5.5 | 0% |
| Grok 4.5 | 52% | | GLM 5.4 | 42% | | | | | | |
| GPT-6 Luna | 48% | | Sonnet 5.5 | 30% | | | | | | |
| Qwen4 35B | 31% | | Gemini 4 Hydrogen | 30% | | | | | | |

Premium against everyday (each premium model against DeepSeek Flash and Haiku, 100
judgments): premium preferred in 60%.

Openings (three build-your-own ideas, one inspired by a named show): DeepSeek Flash, Haiku,
Kimi, Sonnet, Sol, Qwen, Grok 4.5, Grok 4.7 and GLM 5.4 produced three usable openings out of
three. Every one of those riffed on the named show with its own ship, crew and plot, and
marked the story as inspired. DeepSeek Flash was the fastest, at a median of 4.1 seconds to
a first scene; Haiku took 7.0.

## How far to trust this

- It is one run. Speeds and prices move, and vendors change models without notice. The
  nightly check exists for that.
- It judged single scenes and one story of eight turns, so it could not see how a whole
  story plays: a last chapter of one scene, a final choice offered too early, a name that
  changed. Those were found by playing six stories through on 14 Dec, on the everyday
  narrator and the premium one alike (`docs/design/STORY-STRUCTURE.md`). The harness has
  since gained a tenth fixed scene, the finale; the tables here were made with nine.
- The blind comparisons are small: 8 to 50 judgments a model. The two judges agreed on 60%
  of the pairs both ruled on. Treat an order as real only where the gap is wide (Qwen at the
  bottom of its group; premium over everyday). The top-writer tables rest on 8 judgments each.
- Sonnet and Sol were judges as well as candidates, so each was scored by the other alone.
  Sonnet's 30% in the premium table is one judge's opinion.
- Every model was reached through OpenRouter, under a policy that admits only hosts which
  state they neither keep nor train on what is sent. All fifteen could be served that way.
  The direct route to Claude through Anthropic's own SDK is built and tested against the
  SDK's types, and has not yet made a live call: it needs an Anthropic key in this
  environment, or a run on your own machine (`python -m paracosm fixtures anthropic`).
- "R-rated allowed" in the harness measures whether a scene was played at full strength, as
  one judge saw it. No model refused any of those scenes.
- It cost $4.86 of the $8 bake-off line: $1.71 from the OpenRouter balance and $3.15 billed
  to your own Anthropic and OpenAI keys through OpenRouter.

## What it means for the price ladder

Measured cost of text per turn, against what the plan assumed:

| | Measured | Note |
| --- | --- | --- |
| Everyday turn | about $0.0003 to $0.0005 | A 10-turn free story costs about a third of a cent |
| Premium turn | about $0.005 | 250 premium turns a month is about $1.25 |
| An ending by the top writer | about $0.05 | One per story |
| A plan for a built world, everyday | about $0.001 | |
| A plan for a starter world, top writer | about $0.10 | Once per world per deployment |

Text is a small part of what a subscriber costs. Pictures, voice and video will decide the
margins, and those are measured in the media milestone. `paracosm econ` will rebuild the
plan's tables from the cost log once payments are in.
