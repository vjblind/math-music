# Curve -> Note Arranger (Web / Flask version)
# Plot math functions, generate MIDI note sequences from curves
import re, math, random, json, csv, os
from datetime import datetime
import numpy as np
from flask import Flask, render_template, request, jsonify, send_file

app = Flask(__name__)

import math as _math
safe = {n: getattr(_math, n) for n in dir(_math) if not n.startswith("_")}
safe.update({"np": np, "random": random})

SCALES = {
    "C Major": [0,2,4,5,7,9,11],
    "A Minor": [0,2,3,5,7,8,10],
    "C Pentatonic": [0,2,4,7,9],
    "Chromatic": list(range(12))
}

def clamp(v, a, b):
    return max(a, min(b, v))

def quantize_midi(note, scale):
    if scale == "Chromatic" or scale not in SCALES:
        return int(round(note))
    s = SCALES[scale]
    octave = (note // 12) * 12
    candidates = []
    for o in (-24, -12, 0, 12, 24):
        for iv in s:
            candidates.append(octave + o + iv)
    return int(min(candidates, key=lambda p: abs(p - note)))

CART_X_MIN, CART_X_MAX = -32, 32
CART_Y_MIN, CART_Y_MAX = -127, 127

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/eval-curves", methods=["POST"])
def eval_curves():
    data = request.get_json()
    curves = data.get("curves", [])
    t = data.get("t", 0.0)
    xs = np.linspace(CART_X_MIN, CART_X_MAX, 400)
    result = []
    for c in curves:
        try:
            code = compile(c["expr"], "<string>", "eval")
            pts = []
            for x in xs:
                y = float(eval(code, {"x": x, "t": t, **safe}))
                pts.append({"x": round(float(x), 4), "y": round(y, 4)})
            result.append({"id": c["id"], "name": c.get("name", ""), "color": c.get("color", "#00ffd5"), "points": pts})
        except Exception as e:
            result.append({"id": c["id"], "error": str(e)})
    return jsonify(result)

@app.route("/generate", methods=["POST"])
def generate():
    data = request.get_json()
    curves = data.get("curves", [])
    bpm = float(data.get("bpm", 60))
    beats = int(data.get("beats", 4))
    subdiv = int(data.get("subdiv", 4))
    density = float(data.get("density", 0.9))
    swing = float(data.get("swing", 0.0))
    min_midi = int(data.get("minMidi", 48))
    max_midi = int(data.get("maxMidi", 84))
    scale_name = data.get("scale", "C Major")
    quantize = data.get("quantize", True)
    mapping = data.get("mapping", "Average")
    t = float(data.get("t", 0.0))

    total_steps = beats * subdiv
    if total_steps <= 0: total_steps = 1
    step_dur = (60.0 / bpm) / subdiv
    xs = np.linspace(CART_X_MIN, CART_X_MAX, total_steps, endpoint=False)

    seq = []
    for i, x in enumerate(xs):
        if random.random() > density: continue
        swing_off = (swing * step_dur) if (i % 2 == 1) else 0.0
        ys = []
        for c in curves:
            try:
                code = compile(c["expr"], "<string>", "eval")
                y = float(eval(code, {"x": x, "t": t, **safe}))
                ys.append(y)
            except:
                ys.append(0.0)
        if not ys: continue
        if mapping == "Average":
            y = sum(ys) / len(ys)
        elif mapping == "Sum":
            y = sum(ys)
        elif mapping == "Max":
            y = max(ys)
        else:
            y = ys[0] if ys else 0

        yn = clamp((y - CART_Y_MIN) / (CART_Y_MAX - CART_Y_MIN), 0.0, 1.0)
        midi_f = min_midi + yn * (max_midi - min_midi)
        midi = int(round(midi_f))
        vel = int(clamp(30 + 100 * abs((y - (CART_Y_MIN + CART_Y_MAX)/2) / (CART_Y_MAX - CART_Y_MIN)), 1, 127))
        dur = max(0.02, step_dur * (0.25 + 0.75 * yn))

        if quantize and scale_name in SCALES:
            midi = quantize_midi(midi, scale_name)

        time_abs = round(i * step_dur + swing_off, 4)
        seq.append({"time": time_abs, "note": midi, "dur": round(dur, 4), "vel": vel, "step": i})

    seq.sort(key=lambda e: e["time"])
    return jsonify({"sequence": seq, "totalTime": round(beats * 60.0 / bpm, 4)})

@app.route("/export-csv", methods=["POST"])
def export_csv():
    seq = request.get_json().get("sequence", [])
    if not seq:
        return jsonify({"error": "Empty sequence"}), 400
    fname = f"sequence_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    path = os.path.join("static", fname)
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["time_s", "note", "dur_s", "vel", "step"])
        for e in seq:
            w.writerow([e["time"], e["note"], e["dur"], e["vel"], e["step"]])
    return jsonify({"file": f"/static/{fname}"})

@app.route("/export-midi", methods=["POST"])
def export_midi():
    try:
        import mido
    except ImportError:
        return jsonify({"error": "mido not installed"}), 500
    seq = request.get_json().get("sequence", [])
    bpm = float(request.get_json().get("bpm", 60))
    if not seq:
        return jsonify({"error": "Empty sequence"}), 400
    mid = mido.MidiFile()
    track = mido.MidiTrack(); mid.tracks.append(track)
    tempo = mido.bpm2tempo(bpm)
    track.append(mido.MetaMessage('set_tempo', tempo=tempo))
    ppq = mid.ticks_per_beat
    events = []
    for e in seq:
        st = int(e["time"] * ppq * (bpm / 60.0))
        lt = int(e["dur"] * ppq * (bpm / 60.0))
        events.append(("on", st, e["note"], e["vel"]))
        events.append(("off", st + lt, e["note"], 0))
    events.sort(key=lambda a: a[1])
    last = 0
    for ev in events:
        typ, tick, note, vel = ev
        dt = tick - last; last = tick
        if typ == "on":
            track.append(mido.Message('note_on', note=note, velocity=vel, time=dt))
        else:
            track.append(mido.Message('note_off', note=note, velocity=vel, time=dt))
    fname = f"sequence_{datetime.now().strftime('%Y%m%d_%H%M%S')}.mid"
    path = os.path.join("static", fname)
    mid.save(path)
    return jsonify({"file": f"/static/{fname}"})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
