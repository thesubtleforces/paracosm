# What fal.ai really answers

Each file is one real request made on 12 Dec 2026 through the engine's own adapter
(`paracosm/media/fal.py`): everything sent and everything that came back, in order. Request
ids and file addresses have been replaced; nothing else is changed.

| File | What was asked for |
| --- | --- |
| `picture.json` | Turn art (FLUX 3 Klein, text to image) |
| `consistent.json` | The same scene redrawn from a reference picture (Klein Edit) |
| `key_art.json` | Key art (FLUX 3). It returns its own size and no safety flags |
| `voice.json` | A line read aloud (xAI TTS). An MP3 |
| `clip.json` | Five seconds of motion with sound from a still (H3 Max Turbo). An MP4 |
| `refused.json` | A request with a wrong setting. The queue accepts it, says it is COMPLETED, and refuses only when the result is fetched (422) |

While work is in progress the status address answers 202, not 200.
