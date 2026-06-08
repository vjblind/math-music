# CURVE ARRANGER // MATH → MUSIC

**Plot math functions. Generate MIDI sequences. Two platforms.**

```
kivy-version/    Desktop app (Python / Kivy) — cyberpunk neon GUI
web-version/     Web app (Flask + Canvas) — browser-based
```

## What it does

Add mathematical curves (like `50*sin(x-4*t)`), tweak parameters (BPM, scale, density, swing), and generate MIDI note sequences. See the result as a piano roll and export to CSV or MIDI.

## Quick start

```bash
# Kivy
cd kivy-version
.venv\Scripts\python main.py

# Web
cd web-version
conda activate base  # or hunyuan3d
python app.py        # → http://localhost:5000
```

## Key features

- Add/name/edit/remove curves live — no popups
- Cartesian & polar graph with animated playhead
- Cross-curve references (`C0`, `bass` → auto-resolved)
- Parameters: BPM, beats, subdivision, density, swing, scale quantize, mapping modes
- Real-time piano roll with playhead
- CSV export + MIDI export (requires `mido`)
- Cyberpunk dark theme with dot-grid background

## Project structure

```
math music/
├── README.md
├── ARCHITECTURE_REVIEW.md     # Production critique + refactor blueprint
├── todo.md                     # Priority-ranked improvements
├── .gitignore
├── kivy-version/
│   ├── main.py                 # 658-line Kivy app (single file)
│   ├── .venv/                  # Virtual env (numpy + kivy)
│   ├── requirements.txt
│   └── run.bat
└── web-version/
    ├── app.py                  # Flask backend (169 lines)
    ├── templates/index.html    # 89-line HTML UI
    ├── static/style.css        # Cyberpunk CSS theme
    ├── static/script.js        # Canvas plotting + client logic
    ├── .venv/                  # or use conda base/hunyuan3d
    ├── requirements.txt
    └── run.bat
```
