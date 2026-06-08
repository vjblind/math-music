# Curve -> Note Arranger (Cyberpunk Kivy)
# Plot math functions, generate MIDI note sequences from curves
import re, math, random, csv, os
from datetime import datetime
import numpy as np
from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import Color, Rectangle, Line, Ellipse, RoundedRectangle
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.label import Label
from kivy.uix.button import Button
from kivy.uix.textinput import TextInput
from kivy.uix.slider import Slider
from kivy.uix.spinner import Spinner
from kivy.uix.checkbox import CheckBox
from kivy.uix.togglebutton import ToggleButton
from kivy.uix.widget import Widget
from kivy.utils import get_color_from_hex, get_random_color

# Theme
CYBER_BG    = get_color_from_hex("#04050a")
PANEL_BG    = get_color_from_hex("#0a0d16")
NEON_CYAN   = get_color_from_hex("#00ffd5")
NEON_PINK   = get_color_from_hex("#ff33cc")
NEON_YELLOW = get_color_from_hex("#ffd24d")
GRID_DOT    = get_color_from_hex("#151e2e")
TEXT_COLOR  = get_color_from_hex("#e6f7ff")
ERROR_RED   = get_color_from_hex("#ff4d6d")

Window.clearcolor = CYBER_BG

import math as _math
safe = {n: getattr(_math, n) for n in dir(_math) if not n.startswith("_")}
safe.update({"np": np, "random": random})

SCALES = {
    "C Major": [0,2,4,5,7,9,11],
    "A Minor": [0,2,3,5,7,8,10],
    "C Pentatonic": [0,2,4,7,9],
    "Chromatic": list(range(12))
}

def clamp(v,a,b): return max(a,min(b,v))

def quantize_midi(note, scale):
    if scale == SCALES["Chromatic"]:
        return int(round(note))
    octave = (note // 12) * 12
    candidates = []
    for o in (-24, -12, 0, 12, 24):
        for iv in scale:
            candidates.append(octave + o + iv)
    nearest = min(candidates, key=lambda p: abs(p-note))
    return int(round(nearest))

CART_X_MIN, CART_X_MAX = -32, 32
CART_Y_MIN, CART_Y_MAX = -127, 127
POLAR_T_MIN, POLAR_T_MAX = 0, 2*math.pi
POLAR_R_MAX = 127
RESOLUTION = 600

def preprocess_expr(expr, curves):
    if expr is None:
        return "0"
    try: s = str(expr)
    except: return "0"
    s = re.sub(r'\bC(\d+)\b(?!\s*\()', r'C\1(x)', s)
    names = []
    for c in curves:
        if hasattr(c, "name") and isinstance(c.name, str) and c.name.isidentifier() and c.name not in safe:
            names.append(c.name)
    names.sort(key=lambda n: -len(n))
    for nm in names:
        s = re.sub(r'\b' + re.escape(nm) + r'\b(?!\s*\()', nm + '(x)', s)
    return s

class Curve:
    _next_id = 0
    def __init__(self, expr, color=None, name=None):
        self.id = Curve._next_id
        Curve._next_id += 1
        self.expr = expr
        self.color = tuple(color) if color is not None else tuple(get_random_color())
        self.phase_offset = random.random() * 0.5
        self.name = name if (name and isinstance(name, str)) else f"C{self.id}"
        self._compile(expr)

    def _compile(self, expr):
        try: self.code = compile(expr, "<string>", "eval")
        except: self.code = compile("0", "<string>", "eval")

    def set_expr(self, expr, curves_for_preproc=None):
        if curves_for_preproc is None:
            pre = re.sub(r'\bC(\d+)\b(?!\s*\()', r'C\1(x)', expr if expr is not None else "")
        else:
            pre = preprocess_expr(expr, curves_for_preproc)
        self.expr = pre
        self._compile(pre)

    def set_name(self, new_name):
        if isinstance(new_name, str):
            nm = new_name.strip().replace(' ', '_')
            if nm and nm.isidentifier() and nm not in safe:
                self.name = nm
                return True
        return False

    def eval(self, x, t=0.0, ctx=None):
        try:
            if ctx:
                return float(eval(self.code, {"x": x, "t": t, **safe, **ctx}))
            else:
                return float(eval(self.code, {"x": x, "t": t, **safe}))
        except:
            return 0.0

class BackgroundGrid(Widget):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        Clock.schedule_interval(self._redraw, 0.5)
    def _redraw(self, dt):
        self.canvas.clear()
        with self.canvas:
            Color(*GRID_DOT)
            spacing = 28
            for x in range(int(self.x), int(self.right), spacing):
                for y in range(int(self.y), int(self.top), spacing):
                    Ellipse(pos=(x-1, y-1), size=(2, 2))

class GraphWidget(Widget):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.padding = 18
        self.curves = []
        self.is_polar = False
        self.bpm = 60.0
        self.beat_time = 0.0
        self.play = True
        self.beats_per_measure = 4
        self.dot_xs = np.linspace(CART_X_MIN, CART_X_MAX, 8)
        Clock.schedule_interval(self._update, 1/60.0)

    def _pad(self):
        return self.padding if not isinstance(self.padding, (tuple,list)) else self.padding[0]

    def _map_cart(self, x, y):
        pad = self._pad()
        w = max(1, self.width - 2*pad)
        h = max(1, self.height - 2*pad)
        x0 = self.x + pad; y0 = self.y + pad
        sx = (x - CART_X_MIN)/(CART_X_MAX - CART_X_MIN)
        sy = (y - CART_Y_MIN)/(CART_Y_MAX - CART_Y_MIN)
        return x0 + sx*w, y0 + sy*h

    def _map_polar(self, r, th):
        pad = self._pad()
        size = max(1, min(self.width,self.height) - 2*pad)
        cx = self.x + self.width/2; cy = self.y + self.height/2
        rn = clamp(r, 0, POLAR_R_MAX)/POLAR_R_MAX
        return cx + (size/2)*rn*math.cos(th), cy + (size/2)*rn*math.sin(th)

    def _build_curve_context(self):
        ctx = {}
        for c in self.curves:
            ctx[f"C{c.id}"] = (lambda *a, **k: 0.0)
        for c in self.curves:
            def make_fn(curve_ref):
                return lambda x, t=0.0, _curve=curve_ref, _ctx=ctx: _curve.eval(x, t, _ctx)
            ctx[f"C{c.id}"] = make_fn(c)
        for c in self.curves:
            if isinstance(c.name, str) and c.name.isidentifier() and c.name not in safe:
                if c.name not in ctx:
                    ctx[c.name] = ctx.get(f"C{c.id}")
        return ctx

    def _update(self, dt):
        if self.play:
            self.beat_time += dt
        self.canvas.clear()
        with self.canvas:
            Color(*PANEL_BG)
            Rectangle(pos=self.pos, size=self.size)
            Color(*GRID_DOT)
            spacing = 28
            for x in range(int(self.x), int(self.right), spacing):
                for y in range(int(self.y), int(self.top), spacing):
                    Ellipse(pos=(x-1, y-1), size=(2, 2))

            if not self.is_polar:
                for i in range(CART_X_MIN, CART_X_MAX+1, 8):
                    Color(*NEON_CYAN) if i == 0 else Color(*GRID_DOT)
                    x1,y1 = self._map_cart(i, CART_Y_MIN); x2,y2 = self._map_cart(i, CART_Y_MAX)
                    Line(points=[x1,y1,x2,y2], width=1)
                for j in range(CART_Y_MIN, CART_Y_MAX+1, 32):
                    Color(*NEON_CYAN) if j == 0 else Color(*GRID_DOT)
                    x1,y1 = self._map_cart(CART_X_MIN, j); x2,y2 = self._map_cart(CART_X_MAX, j)
                    Line(points=[x1,y1,x2,y2], width=1)
            else:
                pad = self._pad(); size = max(1, min(self.width,self.height)-2*pad)
                cx = self.x + self.width/2; cy = self.y + self.height/2
                Color(*GRID_DOT)
                for r_frac in (0.25, 0.5, 0.75, 1.0):
                    radius = (size/2) * r_frac
                    Ellipse(pos=(cx-radius, cy-radius), size=(2*radius, 2*radius))
                for k in range(8):
                    angle = 2*math.pi*k/8
                    x2 = cx + (size/2) * math.cos(angle); y2 = cy + (size/2) * math.sin(angle)
                    Line(points=[cx, cy, x2, y2], width=1)

            period_beat = 60.0 / max(1.0, self.bpm)
            measure_len = max(0.0001, self.beats_per_measure * period_beat)
            phase = (self.beat_time % measure_len) / measure_len
            ctx = self._build_curve_context()
            t = self.beat_time

            for curve in self.curves:
                if not self.is_polar:
                    xs = np.linspace(CART_X_MIN, CART_X_MAX, RESOLUTION)
                    pts = []
                    for x in xs:
                        y = curve.eval(x, t, ctx)
                        pts.extend(self._map_cart(x, y))
                    Color(*curve.color)
                    if pts:
                        Line(points=pts, width=1.4)
                    for i, dx in enumerate(self.dot_xs):
                        y = curve.eval(dx, t, ctx)
                        px, py = self._map_cart(dx, y)
                        s = 6 * (0.8 + 0.4 * math.sin(2*math.pi*(phase*2 + (i/8) + curve.phase_offset)))
                        Color(1, 0, 0, 1)
                        Ellipse(pos=(px - s/2, py - s/2), size=(s, s))
                    x_play = CART_X_MIN + phase * (CART_X_MAX - CART_X_MIN)
                    y_play = curve.eval(x_play, t, ctx)
                    px, py = self._map_cart(x_play, y_play)
                    Color(*NEON_YELLOW)
                    Ellipse(pos=(px - 6, py - 6), size=(12, 12))
                else:
                    thetas = np.linspace(POLAR_T_MIN, POLAR_T_MAX, RESOLUTION)
                    pts = []
                    for th in thetas:
                        r = curve.eval(th, t, ctx)
                        pts.extend(self._map_polar(r, th))
                    Color(*curve.color)
                    if pts:
                        Line(points=pts, width=1.4)
                    for i, th in enumerate(np.linspace(POLAR_T_MIN, POLAR_T_MAX, 8, endpoint=False)):
                        r = curve.eval(th, t, ctx)
                        px, py = self._map_polar(r, th)
                        s = 6 * (0.8 + 0.4 * math.sin(2*math.pi*(phase*2 + (i/8) + curve.phase_offset)))
                        Color(1, 0, 0, 1)
                        Ellipse(pos=(px - s/2, py - s/2), size=(s, s))
                    ang = POLAR_T_MIN + phase * (POLAR_T_MAX - POLAR_T_MIN)
                    r_play = curve.eval(ang, t, ctx)
                    px, py = self._map_polar(r_play, ang)
                    Color(*NEON_YELLOW)
                    Ellipse(pos=(px - 6, py - 6), size=(12, 12))

class ASCIIAnim(Label):
    frames = [
        "  [ CYBER ]  ",
        "  [ CYBER ]> ",
        " >[ CYBER ]  ",
        "  [ CYBER ]< ",
        "  [ CYBER ]  ",
        " <[ CYBER ]  ",
    ]
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.text = self.frames[0]
        self.idx = 0
        self.font_size = 14
        self.color = NEON_CYAN
        self.bold = True
        self.font_name = "Roboto"
        Clock.schedule_interval(self._tick, 0.3)
    def _tick(self, dt):
        self.idx = (self.idx + 1) % len(self.frames)
        self.text = self.frames[self.idx]

class MainScreen(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(orientation="horizontal", spacing=10, padding=10, **kwargs)
        left = BoxLayout(orientation="vertical", spacing=8, size_hint_x=0.65)
        self.graph = GraphWidget(size_hint_y=0.72)
        left.add_widget(self.graph)

        ctrl_box = BoxLayout(orientation="vertical", size_hint_y=0.28, spacing=6)
        top_row = BoxLayout(size_hint_y=None, height=36, spacing=6)
        self.new_expr_input = TextInput(text="10*sin(x*2 - t)", multiline=False, size_hint_x=0.5,
                                        background_color=(0.05,0.08,0.15,1), foreground_color=TEXT_COLOR,
                                        cursor_color=NEON_CYAN)
        add_btn = Button(text="+ CURVE", size_hint_x=0.15, background_normal="",
                         background_color=(0.1,0.2,0.4,1), color=NEON_CYAN, bold=True)
        add_btn.bind(on_release=self._add_curve_from_input)
        self.polar_btn = ToggleButton(text="POLAR", size_hint_x=None, width=80,
                                      background_normal="", background_color=(0.1,0.2,0.4,1), color=NEON_PINK)
        self.polar_btn.bind(on_release=self.toggle_polar)
        self.play_btn = ToggleButton(text="PLAY", size_hint_x=None, width=80, state="down",
                                     background_normal="", background_color=(0.1,0.2,0.4,1), color=NEON_YELLOW)
        self.play_btn.bind(on_release=self.toggle_play)
        top_row.add_widget(self.new_expr_input); top_row.add_widget(add_btn)
        top_row.add_widget(self.polar_btn); top_row.add_widget(self.play_btn)
        ctrl_box.add_widget(top_row)

        self.curve_grid = GridLayout(cols=4, size_hint_y=None, spacing=6, padding=[0,4])
        self.curve_grid.bind(minimum_height=self.curve_grid.setter("height"))
        sv = ScrollView()
        sv.add_widget(self.curve_grid)
        ctrl_box.add_widget(sv)
        left.add_widget(ctrl_box)

        right = BoxLayout(orientation="vertical", spacing=8, size_hint_x=0.35)
        pg = GridLayout(cols=2, size_hint_y=None, height=220, spacing=6, row_force_default=True, row_default_height=32)

        lbl_style = {"color": TEXT_COLOR, "font_size": 12}
        inp_style = {"background_color": (0.05,0.08,0.15,1), "foreground_color": TEXT_COLOR, "cursor_color": NEON_CYAN}
        sl_style = {"value_track_color": NEON_CYAN, "value_track": True, "value_track_width": 3}

        pg.add_widget(Label(text="BPM", **lbl_style))
        self.bpm_in = TextInput(text="60", multiline=False, **inp_style)
        self.bpm_in.bind(on_text_validate=self._bpm_changed)
        pg.add_widget(self.bpm_in)

        pg.add_widget(Label(text="Beats/measure", **lbl_style))
        self.beats_sp = Spinner(text="4", values=[str(i) for i in range(1,9)],
                                background_color=(0.05,0.08,0.15,1), color=NEON_CYAN)
        self.beats_sp.bind(text=self._beats_changed)
        pg.add_widget(self.beats_sp)

        pg.add_widget(Label(text="Subdivision", **lbl_style))
        self.sub_sp = Spinner(text="4", values=("1","2","3","4","6","8","12","16"),
                              background_color=(0.05,0.08,0.15,1), color=NEON_CYAN)
        self.sub_sp.bind(text=lambda *_: self.schedule_generate())
        pg.add_widget(self.sub_sp)

        pg.add_widget(Label(text="Density", **lbl_style))
        self.density = Slider(min=0, max=1, value=0.9, **sl_style)
        self.density.bind(value=lambda *_: self.schedule_generate())
        pg.add_widget(self.density)

        pg.add_widget(Label(text="Swing", **lbl_style))
        self.swing = Slider(min=0, max=0.5, value=0.0, **sl_style)
        self.swing.bind(value=lambda *_: self.schedule_generate())
        pg.add_widget(self.swing)

        pg.add_widget(Label(text="Min MIDI", **lbl_style))
        self.min_s = Slider(min=24, max=84, value=48, **sl_style)
        self.min_s.bind(value=lambda *_: self.schedule_generate())
        pg.add_widget(self.min_s)

        pg.add_widget(Label(text="Max MIDI", **lbl_style))
        self.max_s = Slider(min=36, max=108, value=84, **sl_style)
        self.max_s.bind(value=lambda *_: self.schedule_generate())
        pg.add_widget(self.max_s)

        pg.add_widget(Label(text="Scale", **lbl_style))
        self.scale_sp = Spinner(text="C Major", values=tuple(SCALES.keys()),
                                background_color=(0.05,0.08,0.15,1), color=NEON_CYAN)
        self.scale_sp.bind(text=lambda *_: self.schedule_generate())
        pg.add_widget(self.scale_sp)

        pg.add_widget(Label(text="Quantize", **lbl_style))
        qc = BoxLayout()
        self.quant_cb = CheckBox(active=True, color=NEON_CYAN)
        self.quant_cb.bind(active=lambda *_: self.schedule_generate())
        qc.add_widget(self.quant_cb); qc.add_widget(Label(text="on", color=TEXT_COLOR))
        pg.add_widget(qc)

        right.add_widget(pg)
        map_box = BoxLayout(size_hint_y=None, height=36)
        map_box.add_widget(Label(text="Map:", color=TEXT_COLOR))
        self.map_spinner = Spinner(text="Average", values=("Average","Sum","Max","Curve0/Curve1 rhythm"),
                                   background_color=(0.05,0.08,0.15,1), color=NEON_CYAN)
        self.map_spinner.bind(text=lambda *_: self.schedule_generate())
        map_box.add_widget(self.map_spinner)
        right.add_widget(map_box)

        ctl = BoxLayout(size_hint_y=None, height=40, spacing=6)
        gen_btn = Button(text="GENERATE", background_normal="", background_color=(0.1,0.3,0.5,1),
                         color=NEON_CYAN, bold=True)
        gen_btn.bind(on_release=lambda *_: self.generate())
        csv_btn = Button(text="CSV", background_normal="", background_color=(0.1,0.2,0.4,1), color=NEON_CYAN)
        csv_btn.bind(on_release=lambda *_: self.export_csv())
        midi_btn = Button(text="MIDI", background_normal="", background_color=(0.1,0.2,0.4,1), color=NEON_PINK)
        midi_btn.bind(on_release=lambda *_: self.export_midi())
        ctl.add_widget(gen_btn); ctl.add_widget(csv_btn); ctl.add_widget(midi_btn)
        right.add_widget(ctl)

        right.add_widget(Label(text="[ SEQUENCE ]", color=NEON_CYAN, size_hint_y=None, height=20, bold=True))
        self.seq_grid = GridLayout(cols=1, size_hint_y=None)
        self.seq_grid.bind(minimum_height=self.seq_grid.setter("height"))
        seq_sv = ScrollView()
        seq_sv.add_widget(self.seq_grid)
        right.add_widget(seq_sv)

        right.add_widget(Label(text="[ PIANO ROLL ]", color=NEON_CYAN, size_hint_y=None, height=20, bold=True))
        self.roll = Widget(size_hint_y=0.45)
        right.add_widget(self.roll)

        self.add_widget(left); self.add_widget(right)

        self.graph.curves = [
            Curve("50*sin(x-4*t)", (0,1,0.83,1), name="lead"),
            Curve("50*cos(x-3*t)", (1,0.2,0.8,1), name="bass")
        ]
        for c in self.graph.curves:
            c.set_expr(c.expr, self.graph.curves)

        self.sequence = []
        self._pending_gen = None
        self._refresh_curve_list()
        Clock.schedule_once(lambda dt: self.generate(), 0.12)
        Clock.schedule_interval(self._update_roll, 1/30.0)

    def _add_curve_from_input(self, *_):
        e = self.new_expr_input.text.strip()
        if not e: return
        c = Curve(e, get_random_color())
        base = c.name
        existing = {cr.name for cr in self.graph.curves}
        if base in existing:
            i = 1
            while f"{base}_{i}" in existing: i += 1
            c.name = f"{base}_{i}"
        c.set_expr(c.expr, self.graph.curves + [c])
        self.graph.curves.append(c)
        self.new_expr_input.text = ""
        self._refresh_curve_list()
        self.schedule_generate()

    def _refresh_curve_list(self):
        self.curve_grid.clear_widgets()
        for idx, c in enumerate(self.graph.curves):
            sw = Button(text=str(c.id), size_hint_y=None, height=30, size_hint_x=None, width=36,
                        background_normal="", background_color=c.color)
            name_in = TextInput(text=c.name, multiline=False, size_hint_y=None, height=30, size_hint_x=None, width=90,
                                background_color=(0.05,0.08,0.15,1), foreground_color=TEXT_COLOR, cursor_color=NEON_CYAN)
            name_in.bind(on_text_validate=lambda inst, i=idx: self._update_curve_name(i, inst.text))
            name_in.bind(focus=lambda inst, focused, i=idx: (not focused) and self._update_curve_name(i, inst.text))
            expr_in = TextInput(text=c.expr, multiline=False, size_hint_y=None, height=30,
                                background_color=(0.05,0.08,0.15,1), foreground_color=TEXT_COLOR, cursor_color=NEON_CYAN)
            expr_in.bind(on_text_validate=lambda inst, i=idx: self._update_curve_expr(i, inst.text))
            expr_in.bind(focus=lambda inst, focused, i=idx: (not focused) and self._update_curve_expr(i, inst.text))
            rm = Button(text="X", size_hint_y=None, height=30, size_hint_x=None, width=36,
                        background_normal="", background_color=(0.3,0.05,0.05,1), color=ERROR_RED)
            rm.bind(on_release=lambda _, i=idx: self._remove_curve(i))
            self.curve_grid.add_widget(sw); self.curve_grid.add_widget(name_in)
            self.curve_grid.add_widget(expr_in); self.curve_grid.add_widget(rm)

    def _update_curve_expr(self, idx, text):
        if not (0 <= idx < len(self.graph.curves)): return
        new = text.strip()
        if not new: return
        self.graph.curves[idx].set_expr(new, self.graph.curves)
        self.schedule_generate()

    def _update_curve_name(self, idx, text):
        if not (0 <= idx < len(self.graph.curves)): return
        new = text.strip().replace(' ', '_')
        if not new or not new.isidentifier(): return
        existing = {c.name for i,c in enumerate(self.graph.curves) if i != idx}
        candidate = new
        if candidate in existing:
            i = 1
            while f"{new}_{i}" in existing: i += 1
            candidate = f"{new}_{i}"
        self.graph.curves[idx].name = candidate
        for c in self.graph.curves:
            c.set_expr(c.expr, self.graph.curves)
        self._refresh_curve_list()
        self.schedule_generate()

    def _remove_curve(self, idx):
        if 0 <= idx < len(self.graph.curves):
            self.graph.curves.pop(idx)
            self._refresh_curve_list()
            for c in self.graph.curves:
                c.set_expr(c.expr, self.graph.curves)
            self.schedule_generate()

    def _bpm_changed(self, *_):
        try: v = float(self.bpm_in.text.strip()); self.graph.bpm = max(1.0, v); self.schedule_generate()
        except: pass

    def _beats_changed(self, spinner, text):
        try: self.graph.beats_per_measure = int(text); self.schedule_generate()
        except: pass

    def toggle_polar(self, *_):
        self.graph.is_polar = not self.graph.is_polar
        for c in self.graph.curves:
            c.set_expr(c.expr, self.graph.curves)
        self._refresh_curve_list()
        self.schedule_generate()

    def toggle_play(self, *_):
        self.graph.play = (self.play_btn.state == "down")

    def schedule_generate(self, delay=0.15):
        if getattr(self, "_pending_gen", None) is not None:
            try: Clock.unschedule(self._pending_gen)
            except: pass
        self._pending_gen = Clock.schedule_once(lambda dt: self.generate(), delay)

    def generate(self):
        self._pending_gen = None
        try: bpm = float(self.bpm_in.text.strip())
        except: bpm = 60.0
        beats = int(self.beats_sp.text)
        subdiv = int(self.sub_sp.text)
        density = float(self.density.value)
        swing = float(self.swing.value)
        min_m = int(self.min_s.value); max_m = int(self.max_s.value)
        scale_name = self.scale_sp.text
        quantize = bool(self.quant_cb.active)
        mapping = self.map_spinner.text
        self.graph.bpm = bpm
        total_steps = beats * subdiv
        if total_steps <= 0: total_steps = 1
        step_dur = (60.0/bpm)/subdiv
        xs = np.linspace(CART_X_MIN, CART_X_MAX, total_steps, endpoint=False)
        t = self.graph.beat_time
        ctx = self.graph._build_curve_context()
        seq = []
        for i, x in enumerate(xs):
            if random.random() > density: continue
            swing_offset = (swing * step_dur) if (i % 2 == 1) else 0.0
            if mapping == "Average":
                y = sum([c.eval(x, t, ctx) for c in self.graph.curves]) / max(1, len(self.graph.curves))
            elif mapping == "Sum":
                y = sum([c.eval(x, t, ctx) for c in self.graph.curves])
            elif mapping == "Max":
                y = max([c.eval(x, t, ctx) for c in self.graph.curves]) if self.graph.curves else 0
            else:
                y = self.graph.curves[0].eval(x, t, ctx) if len(self.graph.curves) > 0 else 0
            yn = (y - CART_Y_MIN) / float(CART_Y_MAX - CART_Y_MIN)
            yn = clamp(yn, 0.0, 1.0)
            midi_f = min_m + yn * (max_m - min_m)
            midi = int(round(midi_f))
            vel = int(clamp(30 + 100 * abs((y - (CART_Y_MIN + CART_Y_MAX)/2) / (CART_Y_MAX - CART_Y_MIN)), 1, 127))
            dur = max(0.02, step_dur * (0.25 + 0.75 * yn))
            if mapping == "Curve0/Curve1 rhythm" and len(self.graph.curves) > 1:
                r = self.graph.curves[1].eval(x, t, ctx)
                rn = clamp((r - CART_Y_MIN) / (CART_Y_MAX - CART_Y_MIN), 0, 1)
                dur = max(0.02, step_dur * (0.1 + rn * 1.5))
            if quantize and scale_name in SCALES:
                midi = quantize_midi(midi, SCALES[scale_name])
            time_abs = i * step_dur + swing_offset
            seq.append({"time": round(time_abs, 4), "note": int(midi), "dur": round(dur, 4), "vel": int(vel), "step": i})
        seq.sort(key=lambda e: e["time"])
        self.sequence = seq
        self._refresh_sequence_view()

    def _refresh_sequence_view(self):
        self.seq_grid.clear_widgets()
        if not self.sequence:
            self.seq_grid.add_widget(Label(text="(empty)", size_hint_y=None, height=28, color=TEXT_COLOR))
            return
        for e in self.sequence:
            self.seq_grid.add_widget(Label(
                text=f"{e['time']:6.3f}s  n:{e['note']:3d}  d:{e['dur']:5.3f}s  v:{e['vel']:3d}",
                size_hint_y=None, height=22, color=TEXT_COLOR))

    def _update_roll(self, dt):
        self.roll.canvas.clear()
        with self.roll.canvas:
            Color(*PANEL_BG); Rectangle(pos=self.roll.pos, size=self.roll.size)
            Color(*GRID_DOT)
            spacing = 28
            for x in range(int(self.roll.x), int(self.roll.right), spacing):
                for y in range(int(self.roll.y), int(self.roll.top), spacing):
                    Ellipse(pos=(x-1, y-1), size=(2, 2))
            seq = getattr(self, "sequence", [])
            if not seq: return
            notes = [e['note'] for e in seq]
            min_n = min(notes) - 2; max_n = max(notes) + 2
            h = self.roll.height; w = self.roll.width
            beat_len = 60.0 / max(1.0, self.graph.bpm)
            measure = self.graph.beats_per_measure * beat_len
            for ev in seq:
                x_rel = (ev['time'] % measure) / measure
                ex = self.roll.x + x_rel * w
                ny = (ev['note'] - min_n) / max(1, (max_n - min_n))
                ey = self.roll.y + ny * h
                ew = max(2, (ev['dur'] / measure) * w)
                eh = max(4, 0.9 * h / max(1, (max_n - min_n)))
                Color(0.2, 0.9, 1, 0.95)
                Rectangle(pos=(ex, ey), size=(ew, eh))
            phase = (self.graph.beat_time % measure) / measure
            Color(*NEON_YELLOW)
            Line(points=[self.roll.x + phase * w, self.roll.y, self.roll.x + phase * w, self.roll.top], width=1.6)

    def export_csv(self):
        if not getattr(self, "sequence", []):
            self._popup("No sequence; generate first.")
            return
        fname = f"sequence_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        try:
            with open(fname, "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(["time_s", "note", "dur_s", "vel", "step"])
                for e in self.sequence:
                    w.writerow([e["time"], e["note"], e["dur"], e["vel"], e["step"]])
            self._popup(f"Exported: {fname}")
        except Exception as ex:
            self._popup(f"Export failed: {ex}")

    def export_midi(self):
        try: import mido
        except:
            self._popup("Install mido: pip install mido")
            return
        if not getattr(self, "sequence", []):
            self._popup("No sequence; generate first.")
            return
        mid = mido.MidiFile()
        track = mido.MidiTrack(); mid.tracks.append(track)
        bpm = float(self.bpm_in.text) if self.bpm_in.text else 60.0
        tempo = mido.bpm2tempo(bpm)
        track.append(mido.MetaMessage('set_tempo', tempo=tempo))
        ppq = mid.ticks_per_beat
        events = []
        for e in self.sequence:
            start_tick = int(e["time"] * ppq * (bpm / 60.0))
            length_tick = int(e["dur"] * ppq * (bpm / 60.0))
            events.append(("on", start_tick, e["note"], e["vel"]))
            events.append(("off", start_tick + length_tick, e["note"], 0))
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
        mid.save(fname)
        self._popup(f"MIDI exported: {fname}")

    def _popup(self, msg):
        from kivy.uix.popup import Popup
        p = Popup(title="INFO", content=Label(text=msg, color=TEXT_COLOR),
                  size_hint=(None,None), size=(460,160),
                  background_color=(0.05,0.08,0.15,1))
        p.open()
        Clock.schedule_once(lambda dt: p.dismiss(), 2.0)

class CurveArrangerApp(App):
    def build(self):
        self.title = "CURVE ARRANGER // CYBERPUNK"
        return MainScreen()

if __name__ == "__main__":
    CurveArrangerApp().run()
