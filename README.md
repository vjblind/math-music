# CURVE ARRANGER // MATH → MUSIC

Plot math functions. Stream MIDI in real time. Two platforms.

```
kivy-version/    Desktop app (Python / Kivy) — cyberpunk neon GUI (1229 lines)
web-version/     Web app (Flask + Canvas) — browser-based
```

## Quick start

```bash
cd kivy-version
.venv\Scripts\python main.py
```

Requires: Python 3.12+, `kivy`, `numpy`, `mido`, `python-rtmidi`, **loopMIDI** running.

---

## MIDI routing — one port, 16 instruments

One MIDI out port (loopMIDI) carries all 16 channels. Each **curve** gets one channel (`ch0`–`ch15`). In your DAW:

| curve | channel → | DAW track | VST |
|-------|-----------|-----------|-----|
| lead  | ch1       | Track 1   | Synth1 |
| bass  | ch2       | Track 2   | SubBass |
| arp   | ch3       | Track 3   | Pluck |
| pad   | ch4       | Track 4   | Pads |

Set each DAW track to receive its channel. **No multi-port needed** — 16 channels = 16 instruments.

Set the channel per curve in the curve list row (`ch0` spinner).

---

## Full workflow — build a track

### 1. Add your instruments (curves)

Type an expression, click **+ CURVE** or pick a **preset** then tweak.

```
50*sin(x - 4*t)        → lead melody
30*cos(x*2 + 3*t)      → arpeggio
50*sin(x*0.7 - 4*t)    → bass line
40*sin(x)*cos(t)        → pad swell
```

### 2. Assign channel per instrument

In each curve row, set `ch0`–`ch15` to match your DAW's track routing.

**Multi mode** (`Map: Multi`) merges all curves into a single stream on ch0 — disable channel routing, treat all curves as one instrument.

### 3. Per-curve compositional controls

Each curve row has:

| control | what it does |
|---------|-------------|
| **expr** | Math formula (`50*sin(x-4*t)`) |
| **gate** | Gate expression — 0 = silent this step. Try `1 if (t%8)<3 else 0` for call/response |
| **vel** | Velocity formula — override default dynamic velocity. Variables: `x`, `t`, `y`, `yn` (0-1 normalized) |
| **÷** | Step ratio — `2` = play every other step (polyrhythm), `3` = every 3rd step |
| **ch** | MIDI channel | |
| **X** | Delete curve |

### 4. Set global parameters

| control | range | what it does |
|---------|-------|-------------|
| BPM | 1-999 | Tempo (accepts automation keywords too — `build(60,140,16)`) |
| Beats | 1-8 | Beats per measure (loop length) |
| Subdivision | 1-16 | Steps per beat (4=16th, 8=32nd notes) |
| Density | 0-1 + auto | Probability a step fires. Auto field accepts keywords |
| Swing | 0-0.5 | Swing/shuffle on even steps |
| Min MIDI | 24-84 | Lowest note mapped from curve bottom |
| Max MIDI | 36-108 | Highest note mapped from curve top |
| Scale | C Major / A Minor / C Pentatonic / Chromatic | Quantize output to scale |
| Quantize | on/off | Toggle scale snap |
| Map | Average/Sum/Max/Multi | Curve→MIDI merge mode |
| **Z** | -64..64 | Global morph variable — use `z` in expressions (`50*sin(x-4*t+z*0.2)`) |

### 5. Go live

Click **LIVE** → engine streams MIDI in real time. Edit formulas, tweak BPM, add/remove curves — changes take effect at the next step. Click **STOP** to end.

No GENERATE needed for live playback. GENERATE is for snapshot preview + export.

### 6. Export

| button | format | what |
|--------|--------|------|
| GEN | (preview) | Generates sequence grid + piano roll display |
| CSV | `.csv` | Timestamped CSV of all note events |
| MIDI | `.mid` | Standard MIDI file (one track per channel) |

### 7. Save/load patches

- **SAVE** → saves all curves + params to `patches/*.json`
- **LOAD** → loads a saved patch

---

## Expression reference

### Variables available in formulas

| var | meaning | available in |
|-----|---------|-------------|
| `x` | Step position (-32 to 32) | expr, gate, vel |
| `t` | Time (elapsed beats) | expr, gate, vel |
| `z` | Z slider value (-64 to 64) | expr, gate, vel |
| `n` / `i` | Step index (0, 1, 2…) | gate, vel |
| `y` | Curve output value | vel |
| `yn` | Normalized 0-1 output | vel |
| `C0`, `C1`… | Other curve outputs at current x,t | expr |
| `lead`, `bass`… | Named curve references | expr |
| `sin`, `cos`, `exp`, `abs`, `sqrt`… | Standard math | all |
| `np` | numpy module | all |
| `random` | random module | all |
| *(custom param)* | Any user param slider | all |

### Automation keywords

Use these in BPM or density auto fields — they auto-expand to time-varying expressions:

| syntax | expands to |
|--------|-----------|
| `build(low,high,dur)` | Ramp from low to high over dur beats |
| `sine(low,high,freq)` | Sine oscillation between low and high |
| `pulse(low,high,dur)` | Square wave — high for dur, then low |
| `ease_in(low,high,rate)` | Exponential ease-in (low→high) |
| `ease_out(low,high,rate)` | Exponential ease-out (high→low) |
| `gate_on(dur,period)` | 1 for dur beats out of period (gate usage) |

Example: BPM field = `build(60,140,32)` → BPM ramps from 60 to 140 over 32 beats.

### Presets (16 built-in)

sine wave, cosine, ramp up/down, square, triangle, sawtooth, noise, envelope, damped sin, sin*cos, modulated, chaos, beat, freq mod, z warp, z morph, z orbit.

---

## Controls — complete reference

### LEFT PANEL (graph + curve editor)
- **Graph** — Cartesian/polar plot with animated playhead
- **Presets** spinner — 16 templates
- **RND** — random expression from 8 templates
- **Expression input** + **+ CURVE** button
- **POLAR** toggle — switch to polar coordinate system
- **PLAY** — animate playhead on graph
- **Curve list** — scrollable 8-column grid: `[name] [expr] [gate] [vel] [÷] [ch] [X]`

### RIGHT PANEL (params + sequence + piano roll)
- **BPM / Beats / Subdiv / Density / Swing / Min/Max MIDI / Scale / Quantize**
- **Map mode** — Average, Sum, Max, Curve0/Curve1 rhythm, Multi
- **Z slider** — global morph variable
- **[ GENERATE ] [ LIVE ] [ port spinner ] [ SAVE ] [ LOAD ] [ CSV ] [ MIDI ]**
- **Sequence grid** — step-by-step note preview
- **Piano roll** — color-coded by curve, animated playhead

---

## FAQ

**Q: One MIDI port but I need more than 16 instruments?**  
A: Each DAW can host multiple multi-timbral instances. Route ch1-8 to one Kontakt, ch9-16 to another. Or open a second loopMIDI port and alternate apps. For now, 16 channels per port.

**Q: Why does the live engine feel slightly loose?**  
A: Windows timer resolution (~15ms) limits micro-timing. Drift correction keeps average tempo accurate. Fine for live jamming; use GENERATE + CSV/MIDI export for tight sequenced playback.

**Q: Can I automate BPM/density during a live stream?**  
A: Yes — type `build(60,140,32)` or `sine(0.3,0.9,0.1)` into BPM or density auto field. Changes take effect immediately (next step boundary).

**Q: Can other curves reference each other?**  
A: Yes. `C0`, `C1`, … or by name: if curve is named `bass`, use `bass` in another curve's expression. Cross-curve references are auto-resolved.

**Q: Error feedback?**  
A: Red text on the curve expression input = syntax error. Invalid expressions evaluate to 0 (no crash).

---

## Project structure

```
math music/
├── README.md
├── ARCHITECTURE_REVIEW.md     # Production critique + refactor blueprint
├── todo.md                     # Priority-ranked improvements
├── .gitignore
├── kivy-version/
│   ├── main.py                 # 1229-line Kivy app
│   ├── .venv/                  # Virtual env (kivy, numpy, mido, python-rtmidi)
│   ├── requirements.txt
│   └── patches/                # Saved patches (.json)
└── web-version/
    ├── app.py                  # Flask backend
    ├── templates/index.html
    ├── static/style.css
    ├── static/script.js
    ├── .venv/                  # or conda
    ├── requirements.txt
    └── run.bat
```
