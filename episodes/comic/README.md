# Comic episodes (daily format from 2026-12-11)

Owner-approved 2026-12-10: an animal narrates what it sees humans do, drawn in comic style B
(halftone, heavy shadows, Dutch angles, burst stickers, yellow narration boxes), voiced by
Chatterbox with "voice 2" (`assets/voice/ref_heart.wav`, a synthetic reference voice).
`python worker/pipeline.py comic` makes the next `stories_per_day` unproduced files here, in name order,
and queues them for the usual 14:30 approval email. `worker/comic_engine.py` renders one file.

Series so far: BENCH REVIEWS (pigeon), FIELD NOTES (cat "Mochi"), DAILY REPORT (dog "Agent Biscuit").

## File format (CX-xxx.json)

| key | what |
|---|---|
| `id`, `series`, `issue` | `CX-009`, header title, badge (`#4`) |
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
`set: [{"at", "dt", "kw", "x", "y"}]` changes, `move: {"at", "dt", "from", "to", "dur"}`,
`anim: [bob, bobfast, walk, tail, wag, blink, breathe, shake, jiggle, glow, type]`):
- cast: `cat` (look, blink, smug, lying, glasses), `dog` (look, tilt, mouth smile|open|flat, ears_up, blink),
  `pigeon` (bob, stone, crust, look ±1), `woman` (expr smile|neutral|gasp|annoyed|blink, look, hold phone|book|keys|none, glow),
  `man` (look, phone, eating)
- props: `sandwich`, `laptop` (typed), `sofa`, `desk`, `shoes`, `keys`, `book`, `bowl` (label, full), `treats`, `lamppost`
- overlays: `text`, `tag` (+arrow), `bubble` (s, tail), `counter` (fmt, n0, n1, over), `dots`, `spotlight`, `plinth`, `leash`, `fact`, `stars`

Check a new file before merging: `TOE_TTS=kokoro python worker/comic_engine.py episodes/comic/CX-009.json /tmp/cx stills`
(Kokoro is only a stand-in for layout checks; the daily run always uses Chatterbox voice 2.)
