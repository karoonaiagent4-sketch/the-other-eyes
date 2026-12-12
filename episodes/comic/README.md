# Comic episodes (daily format from 2026-12-11)

Owner-approved 2026-12-10: an animal narrates what it sees humans do, drawn in comic style B
(halftone, heavy shadows, Dutch angles, burst stickers, yellow narration boxes), voiced by
Chatterbox with "voice 2" (`assets/voice/ref_heart.wav`, a synthetic reference voice).
`python worker/pipeline.py comic` makes the next `stories_per_day` unproduced files here, in name order,
and queues them for the usual 14:30 approval email. `worker/comic_engine.py` renders one file.

Series so far: BENCH REVIEWS (pigeon), FIELD NOTES (cat "Mochi"), DAILY REPORT (dog "Agent Biscuit").

## Story rules: easy to follow for a global audience (owner, 2026-12-12)

Viewers anywhere in the world should understand the clip on first watch, with or without sound.
1. **Clear setup, line 0**: who is talking and what we are watching: "I'm a cat. This is my report on ...".
   The `premise` banner under the title says the same thing for the whole clip ("A CAT'S REPORT: ...").
2. **One idea, three beats**: the problem (what the human does), the attempt (what the animal tries),
   the twist (how it turns out). No stacking extra jokes.
3. **Clear ending**: "Real fact: ..." and then one last line that lands the punchline and links back to the fact.
Plain words and short sentences (16 words at most a line, 24 for the fact line), 12 lines at most, about 30 s.
`beats` names the line where each part starts: `{"setup": 0, "problem": n, "attempt": n, "twist": n, "fact": n, "ending": last}`.
`comic_engine.py` refuses a new-style episode that breaks these rules.

## Topics: keep them varied

Owner, 2026-12-10: stories must not be only about people on their phones. Give every episode a `topic` and pick
from the whole range of human life: cooking, exercise, queuing, shopping, sleeping, dating, office life, cleaning,
travel, celebrations, reading, leaving home, talking to pets, walks, yoga, and so on. Mark phone, laptop and TV stories
`"topic": "screens"`. The daily run holds back a `screens` story while one of the last 3 clips (or one already picked
in the same run) was also `screens`, and uses it later.

## File format (CX-xxx.json)

| key | what |
|---|---|
| `id`, `series`, `issue` | `CX-009`, header title, badge (`#4`) |
| `premise` | banner under the title for the whole clip, e.g. `A CAT'S REPORT: WHY HUMANS LOVE CAKE` |
| `beats` | line index where setup, problem, attempt, twist, fact and ending start (see story rules) |
| `topic` | the human habit the story is about; `screens` for phone/laptop/TV stories (see above) |
| `title`, `description`, `hashtags`, `synopsis_th` | post copy; Thai synopsis goes in the approval email |
| `lines` | narration, one short sentence each (keep 30-45 s total, ~11-14 lines) |
| `pauses` | `{"line index": seconds}` extra pause after a line (default 0.30) |
| `fact` | `{"rows": [2 short rows], "cite": "Author (year), Journal"}`; must match a source |
| `sources` | full references with links; go into the description |
| `silence` | `[[from line, to line]]` music cut (comic pause), with a record-scratch |
| `sfx` | `[{"kind": pop|record|keys|jingle|boop|ding, "at": line, "dt": s, "n": repeats, "gap": s}]` |
| `outro` | last-2.6 s line, e.g. "Follow for more bench reviews" |
| `scenes` | `[{"at": line, "bg": ..., "items": [...], "sticker": {"text", "at", "dt", "y"}}]` |

Backgrounds: `burst` (title/fact), `park`, `room`, `hall`, `kitchen`, `office`, `street`, `close`.

Items (`x`, `y`, `s` scale, `kw` drawing options, `from`/`until` line, `dt` seconds,
`rot` radians, `set: [{"at", "dt", "kw" (may hold rot), "x", "y"}]` changes, `move: {"at", "dt", "from", "to", "dur"}`,
`anim: [bob, bobfast, walk, tail, wag, blink, breathe, shake, jiggle, glow, type]`):
- cast: `cat` (look, blink, smug, lying, glasses), `dog` (look, tilt, mouth smile|open|flat, ears_up, blink),
  `pigeon` (bob, stone, crust, look ±1), `woman` (expr smile|neutral|gasp|annoyed|blink, look, hold phone|book|keys|none, glow),
  `man` (look, phone, eating)
- props: `cake` (candle), `ball`, `mat`, `sandwich`, `laptop` (typed), `sofa`, `desk`, `shoes`, `keys`, `book`, `bowl` (label, full), `treats`, `lamppost`
- overlays: `text`, `tag` (+arrow), `bubble` (s, tail), `counter` (fmt, n0, n1, over), `dots`, `spotlight`, `plinth`, `leash`, `fact`, `stars`

Check a new file before merging: `TOE_TTS=kokoro python worker/comic_engine.py episodes/comic/CX-009.json /tmp/cx stills`
(Kokoro is only a stand-in for layout checks; the daily run always uses Chatterbox voice 2.)
