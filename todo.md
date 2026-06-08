# TODO // Curve Arranger — better path to music

## HIGH PRIORITY (make it musical)

- [ ] **Sound preview** — play sequence in real-time via fluidsynth / Tone.js
- [ ] **Curve presets** — sine, ramp, square, noise, envelope (no typing math)
- [ ] **Visual curve editor** — drag points on graph instead of expressions
- [ ] **Per-curve MIDI channel** — curve 1 = bass ch1, curve 2 = lead ch2, curve 3 = drums ch10

## MEDIUM PRIORITY (polish the workflow)

- [ ] **Save/load patches** — JSON with curves + params
- [ ] **Randomize / mutate** — one button to discover patterns
- [ ] **Scale-aware snapping** — curve y → scale degree, not raw MIDI
- [ ] **Step grid view** — see/edit notes per step like a tracker
- [ ] **Groove templates** — replace abstract swing slider with named feels
- [ ] **Multi-track export** — one MIDI file with separate tracks per curve

## LOW PRIORITY (nice to have)

- [ ] **MIDI input** — control curve params with hardware knobs
- [ ] **Morph between presets** — interpolate curve shapes
- [ ] **Arpeggiator mode** — curves define arp patterns over chords
- [ ] **Pattern chaining** — A/B sections, song structure
- [ ] **Touch-friendly layout** — live performance / tablet
- [ ] **Drop polar mode** — looks cool, musically useless

## CURRENT STATE (what exists)

- Multi-curve live editing ✓
- Cartesian/Polar graph with playhead ✓
- BPM, beats, subdivision, density, swing ✓
- Scale quantize, mapping modes ✓
- Piano roll + sequence list ✓
- CSV/MIDI export (mido optional) ✓
- Cyberpunk neon theme ✓
- Inline name/expr editing ✓
- Named curve autocall (C0, bass → C0(x), bass(x)) ✓

> **The pivot**: stop being a math visualizer that outputs MIDI.  
> Become a musical instrument where curves are the interface.  
> Sound first, math second.
