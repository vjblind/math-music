# Curve -> Note Arranger (Cyberpunk Kivy)
# Plot math functions, generate MIDI note sequences from curves
import re, math, random, csv, os, threading, time
from datetime import datetime
import numpy as np

PRESETS = [
    ("sine wave", "50*sin(x - 4*t)"),
    ("cosine wave", "50*cos(x - 3*t)"),
    ("sine + cos", "50*sin(x*0.5) + 40*cos(t*2)"),
    ("ramp up", "(x - (-32)) / (32 - (-32)) * 127 - 64"),
    ("ramp down", "127 - ((x - (-32)) / (32 - (-32)) * 127 - 64)"),
    ("square", "64 if sin(x*0.5) > 0 else -64"),
    ("triangle", "abs((x % 32) - 16) * 4 - 32"),
    ("sawtooth", "(x % 16) * 4 - 32"),
    ("noise", "random.uniform(-64, 64)"),
    ("envelope", "exp(-abs(x)/8) * 64"),
    ("damped sin", "50*sin(x - 4*t) * exp(-abs(x)/12)"),
    ("sin * cos", "40*sin(x)*cos(t)"),
    ("modulated", "50*sin(x - 4*t) + 30*sin(x*2 + 3*t)"),
    ("chaos", "sum(20*sin((i+1)*x - (4-i)*t) for i in range(3))"),
    ("beat", "50*sin(x*0.7 - 4*t) * abs(sin(t*0.5))"),
    ("freq mod", "50*sin(x - 4*t + 10*sin(x*0.3 - 2*t))"),
    ("z warp", "50*sin(x - 4*t + z*0.2)"),
    ("z morph", "40*sin(x - 4*t) * (1 + 0.01*z) + 30*cos(x*2 + 3*t)"),
    ("z orbit", "50*sin(x - 4*t) * cos(z*0.02) + 40*cos(x*2 + 5*t) * sin(z*0.02)"),
]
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

AUTO_KEYWORDS = {
    "build": "low + (high-low) * ((t % dur) / max(dur, 0.001))",
    "sine": "low + (high-low) * (sin(t*freq*6.2832)*0.5+0.5)",
    "pulse": "high if (t % (dur*2)) < dur else low",
    "ease_in": "low + (high-low) * (1 - exp(-t*rate))",
    "ease_out": "low + (high-low) * exp(-t*rate)",
    "gate_on": "1 if (t % (period*2)) < period else 0",
}

def expand_auto(text):
    if not text or not isinstance(text, str):
        return None
    t = text.strip()
    m = re.match(r'^(\w+)\((.+)\)$', t)
    if m:
        kw, args_str = m.group(1), m.group(2)
        if kw in AUTO_KEYWORDS:
            args = [a.strip() for a in args_str.split(",")]
            template = AUTO_KEYWORDS[kw]
            result = template
            for j, arg in enumerate(args):
                result = result.replace(["low","high","dur","freq","rate","period"][j] if j < 6 else f"arg{j}", arg)
            return result
    try:
        float(t)
        return None
    except ValueError:
        return t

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
    def __init__(self, expr, color=None, name=None, channel=0, gate="1", vel="", step_ratio=1):
        self.id = Curve._next_id
        Curve._next_id += 1
        self.expr = expr
        self.color = tuple(color) if color is not None else tuple(get_random_color())
        self.phase_offset = random.random() * 0.5
        self.name = name if (name and isinstance(name, str)) else f"C{self.id}"
        self.channel = max(0, min(15, channel))
        self.error = ""
        self.gate = gate
        self.vel = vel
        self.step_ratio = step_ratio
        self._compile(expr)
        try: self.gate_code = compile(gate, "<string>", "eval")
        except: self.gate_code = compile("1", "<string>", "eval")
        try: self.vel_code = compile(vel, "<string>", "eval") if vel else None
        except: self.vel_code = None

    def _compile(self, expr):
        try:
            self.code = compile(expr, "<string>", "eval")
            self.error = ""
        except SyntaxError as e:
            self.code = compile("0", "<string>", "eval")
            self.error = f"SyntaxError: {e.msg} at char {e.offset}"
        except Exception as e:
            self.code = compile("0", "<string>", "eval")
            self.error = str(e)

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

    def eval_vel(self, x, t=0.0, y=0.0, yn=0.5, ctx=None):
        ns = {"x": x, "t": t, "y": y, "yn": yn, **safe}
        if ctx: ns.update(ctx)
        try:
            if self.vel_code:
                return int(clamp(float(eval(self.vel_code, ns)), 1, 127))
            v = int(clamp(30 + 100 * abs((y - (CART_Y_MIN + CART_Y_MAX)/2) / (CART_Y_MAX - CART_Y_MIN)), 1, 127))
            return v
        except:
            return 80

    def eval_gate(self, x, t=0.0, step=0, ctx=None):
        try:
            ns = {"x": x, "t": t, "n": step, "i": step, **safe}
            if ctx: ns.update(ctx)
            return float(eval(self.gate_code, ns))
        except:
            return 1.0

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
        self.user_params = {}
        self.z_value = 0.0
        self.curves_lock = threading.RLock()
        self.live_step = 0
        self.live_time = 0.0
        self.live_active_notes = {}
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
        ctx.update(self.user_params)
        ctx["z"] = self.z_value
        return ctx

    def _scan_params(self):
        names = set()
        for c in self.curves:
            for token in re.findall(r'\b[a-zA-Z_]\w*\b', c.expr):
                if token not in safe and token not in ('x', 't', 'z', 'i', 'n', 'y', 'yn', 'C'):
                    names.add(token)
        for c in self.curves:
            for token in re.findall(r'\b[a-zA-Z_]\w*\b', c.name):
                if token not in safe and token not in ('x', 't', 'z', 'i', 'n', 'y', 'yn', 'C'):
                    names.add(token)
        for n in names:
            if n not in self.user_params:
                self.user_params[n] = 50.0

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
                    # ghost curve at z=0 when z is active
                    if abs(self.z_value) > 0.5:
                        ctx0 = {k: v for k, v in ctx.items()}
                        ctx0["z"] = 0.0
                        ghost_pts = []
                        for x in np.linspace(CART_X_MIN, CART_X_MAX, RESOLUTION):
                            y = curve.eval(x, t, ctx0)
                            ghost_pts.extend(self._map_cart(x, y))
                        Color(*curve.color[:3], 0.2)
                        if ghost_pts:
                            Line(points=ghost_pts, width=0.8)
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
        self.preset_spinner = Spinner(text="presets", values=[p[0] for p in PRESETS],
                                       background_color=(0.05,0.08,0.15,1), color=NEON_CYAN,
                                       size_hint_x=None, width=110)
        self.preset_spinner.bind(text=self._apply_preset)
        rnd_btn = Button(text="RND", size_hint_x=None, width=44,
                         background_normal="", background_color=(0.3,0.1,0.3,1), color=NEON_YELLOW, bold=True)
        rnd_btn.bind(on_release=lambda *_: self.new_expr_input.__setattr__('text', self._random_expr()))
        self.new_expr_input = TextInput(text="50*sin(x - 4*t)", multiline=False, size_hint_x=0.5,
                                        background_color=(0.05,0.08,0.15,1), foreground_color=TEXT_COLOR,
                                        cursor_color=NEON_CYAN)
        self.new_expr_input.bind(text=self._validate_expr_input)
        add_btn = Button(text="+ CURVE", size_hint_x=0.15, background_normal="",
                         background_color=(0.1,0.2,0.4,1), color=NEON_CYAN, bold=True)
        add_btn.bind(on_release=self._add_curve_from_input)
        self.polar_btn = ToggleButton(text="POLAR", size_hint_x=None, width=80,
                                      background_normal="", background_color=(0.1,0.2,0.4,1), color=NEON_PINK)
        self.polar_btn.bind(on_release=self.toggle_polar)
        self.play_btn = ToggleButton(text="PLAY", size_hint_x=None, width=80, state="down",
                                     background_normal="", background_color=(0.1,0.2,0.4,1), color=NEON_YELLOW)
        self.play_btn.bind(on_release=self.toggle_play)
        top_row.add_widget(self.preset_spinner); top_row.add_widget(rnd_btn)
        top_row.add_widget(self.new_expr_input); top_row.add_widget(add_btn)
        top_row.add_widget(self.polar_btn); top_row.add_widget(self.play_btn)
        ctrl_box.add_widget(top_row)

        self.curve_grid = GridLayout(cols=8, size_hint_y=None, spacing=4, padding=[0,4])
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
        density_box = BoxLayout(spacing=4)
        self.density = Slider(min=0, max=1, value=0.9, size_hint_x=0.6, **sl_style)
        self.density.bind(value=lambda *_: self.schedule_generate())
        self.density_auto_in = TextInput(text="", multiline=False, size_hint_x=0.4,
                                          background_color=(0.05,0.08,0.15,1), foreground_color=NEON_YELLOW,
                                          cursor_color=NEON_CYAN, hint_text="auto")
        self.density_auto_in.bind(on_text_validate=lambda *_: self.schedule_generate())
        density_box.add_widget(self.density); density_box.add_widget(self.density_auto_in)
        pg.add_widget(density_box)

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
        self.map_spinner = Spinner(text="Average", values=("Average","Sum","Max","Curve0/Curve1 rhythm","Multi"),
                                   background_color=(0.05,0.08,0.15,1), color=NEON_CYAN)
        self.map_spinner.bind(text=lambda *_: self.schedule_generate())
        map_box.add_widget(self.map_spinner)
        right.add_widget(map_box)

        z_box = BoxLayout(size_hint_y=None, height=36)
        z_box.add_widget(Label(text="Z:", color=NEON_PINK, bold=True, size_hint_x=0.08))
        self.z_slider = Slider(min=-64, max=64, value=0, **sl_style)
        self.z_slider.bind(value=self._on_z_change)
        z_box.add_widget(self.z_slider)
        self.z_label = Label(text="0.0", color=TEXT_COLOR, size_hint_x=0.12)
        z_box.add_widget(self.z_label)
        right.add_widget(z_box)

        ctl = BoxLayout(size_hint_y=None, height=40, spacing=6)
        gen_btn = Button(text="GENERATE", background_normal="", background_color=(0.1,0.3,0.5,1),
                         color=NEON_CYAN, bold=True)
        gen_btn.bind(on_release=lambda *_: self.generate())
        self.play_seq_btn = Button(text="LIVE", background_normal="",
                                    background_color=(0.1,0.5,0.2,1), color=NEON_YELLOW, bold=True)
        self.play_seq_btn.bind(on_release=self._toggle_live)
        self.port_spinner = Spinner(text="loopMIDI Port", values=[],
                                     background_color=(0.05,0.08,0.15,1), color=NEON_CYAN,
                                     size_hint_x=None, width=130)
        self.port_spinner.bind(text=lambda s, v: setattr(self, '_midi_port_name', v))
        save_btn = Button(text="SAVE", background_normal="", background_color=(0.1,0.3,0.1,1), color=NEON_CYAN, size_hint_x=None, width=50)
        save_btn.bind(on_release=self._save_patch)
        load_btn = Button(text="LOAD", background_normal="", background_color=(0.3,0.1,0.1,1), color=NEON_CYAN, size_hint_x=None, width=50)
        load_btn.bind(on_release=self._load_patch)
        csv_btn = Button(text="CSV", background_normal="", background_color=(0.1,0.2,0.4,1), color=NEON_CYAN)
        csv_btn.bind(on_release=lambda *_: self.export_csv())
        midi_btn = Button(text="MIDI", background_normal="", background_color=(0.1,0.2,0.4,1), color=NEON_PINK)
        midi_btn.bind(on_release=lambda *_: self.export_midi())
        ctl.add_widget(gen_btn); ctl.add_widget(self.play_seq_btn)
        ctl.add_widget(self.port_spinner); ctl.add_widget(save_btn); ctl.add_widget(load_btn)
        ctl.add_widget(csv_btn); ctl.add_widget(midi_btn)
        right.add_widget(ctl)

        right.add_widget(Label(text="[ SEQUENCE ]", color=NEON_CYAN, size_hint_y=None, height=20, bold=True))
        self.seq_grid = GridLayout(cols=1, size_hint_y=None)
        self.seq_grid.bind(minimum_height=self.seq_grid.setter("height"))
        seq_sv = ScrollView()
        seq_sv.add_widget(self.seq_grid)
        right.add_widget(seq_sv)

        right.add_widget(Label(text="[ PIANO ROLL ]", color=NEON_CYAN, size_hint_y=None, height=20, bold=True))
        self.roll = Widget(size_hint_y=0.35)
        right.add_widget(self.roll)

        self.params_box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=4)
        self.params_box.bind(minimum_height=self.params_box.setter("height"))
        params_label = Label(text="[ PARAMS ]", color=NEON_PINK, size_hint_y=None, height=18, bold=True)
        self.params_sv = ScrollView(size_hint_y=0.18, do_scroll_x=False)
        self.params_sv.add_widget(self.params_box)
        right.add_widget(params_label); right.add_widget(self.params_sv)

        self.add_widget(left); self.add_widget(right)

        self.graph.curves = [
            Curve("50*sin(x-4*t)", (0,1,0.83,1), name="lead"),
            Curve("50*cos(x-3*t)", (1,0.2,0.8,1), name="bass")
        ]
        for c in self.graph.curves:
            c.set_expr(c.expr, self.graph.curves)

        self.sequence = []
        self._pending_gen = None
        self._live_thread = None
        self._live_running = False
        self._live_paused = False
        self._midi_port_name = None
        self._refresh_curve_list()
        self.graph._scan_params()
        self._refresh_params()
        Clock.schedule_once(lambda dt: self._refresh_midi_ports(), 0.5)
        Clock.schedule_interval(lambda dt: self._refresh_midi_ports(), 5.0)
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
        with self.graph.curves_lock:
            self.graph.curves.append(c)
        self.new_expr_input.text = ""
        self._refresh_curve_list()
        self.graph._scan_params()
        self._refresh_params()
        self.schedule_generate()

    def _apply_preset(self, spinner, text):
        for name, expr in PRESETS:
            if name == text:
                self.new_expr_input.text = expr
                break
        spinner.text = "presets"

    def _validate_expr_input(self, inst, text):
        try:
            compile(text.strip() or "0", "<string>", "eval")
            inst.foreground_color = TEXT_COLOR
        except SyntaxError as e:
            inst.foreground_color = ERROR_RED
        except: pass

    @staticmethod
    def _random_expr():
        amp = random.choice([20, 30, 40, 50, 60, 80, 127])
        freq = random.uniform(0.3, 3.0)
        shift = random.uniform(0.5, 5.0)
        fns = [
            f"{amp}*sin(x*{freq:.2f} - {shift:.2f}*t)",
            f"{amp}*cos(x*{freq:.2f} + {shift:.2f}*t)",
            f"{amp}*sin(x*{freq:.2f}) * cos({shift:.2f}*t)",
            f"{amp}*sin(x*{freq:.2f} - {shift:.2f}*t) + {int(amp*0.6)}*cos(x*{random.uniform(0.5,2):.2f} + {random.uniform(0.5,3):.2f}*t)",
            f"{amp}*sin(x*{freq:.2f} - {shift:.2f}*t) * exp(-abs(x)/{int(random.uniform(6,20))})",
            f"{int(amp*0.5)}*sin(x*{freq:.2f}) + {int(amp*0.5)}*sin((x - 32)*{random.uniform(0.5,1.5):.2f})",
            f"sum({int(amp*0.4)}*sin((i+1)*x*{freq:.2f} - ({shift:.1f}-i)*t) for i in range({random.randint(2,4)}))",
            f"{amp}*sin(x*{freq:.2f} - {shift:.2f}*t + {int(random.uniform(5,20))}*sin(x*{random.uniform(0.2,0.8):.2f} - {random.uniform(0.5,2):.2f}*t))",
        ]
        return random.choice(fns)

    def _refresh_curve_list(self):
        self.curve_grid.clear_widgets()
        for idx, c in enumerate(self.graph.curves):
            sw = Button(text=str(c.id), size_hint_y=None, height=28, size_hint_x=None, width=24,
                        background_normal="", background_color=c.color)
            name_in = TextInput(text=c.name, multiline=False, size_hint_y=None, height=28, size_hint_x=None, width=60,
                                background_color=(0.05,0.08,0.15,1), foreground_color=TEXT_COLOR, cursor_color=NEON_CYAN)
            name_in.bind(on_text_validate=lambda inst, i=idx: self._update_curve_name(i, inst.text))
            name_in.bind(focus=lambda inst, focused, i=idx: (not focused) and self._update_curve_name(i, inst.text))
            expr_fg = ERROR_RED if c.error else TEXT_COLOR
            expr_in = TextInput(text=c.expr, multiline=False, size_hint_y=None, height=28,
                                background_color=(0.05,0.08,0.15,1), foreground_color=expr_fg, cursor_color=NEON_CYAN)
            expr_in.bind(on_text_validate=lambda inst, i=idx: self._update_curve_expr(i, inst.text))
            expr_in.bind(focus=lambda inst, focused, i=idx: (not focused) and self._update_curve_expr(i, inst.text))
            gate_in = TextInput(text=c.gate, multiline=False, size_hint_y=None, height=28, size_hint_x=None, width=36,
                                background_color=(0.05,0.08,0.15,1), foreground_color=NEON_YELLOW, cursor_color=NEON_CYAN)
            gate_in.bind(on_text_validate=lambda inst, i=idx: self._update_curve_gate(i, inst.text))
            gate_in.bind(focus=lambda inst, focused, i=idx: (not focused) and self._update_curve_gate(i, inst.text))
            vel_in = TextInput(text=c.vel, multiline=False, size_hint_y=None, height=28, size_hint_x=None, width=36,
                               background_color=(0.05,0.08,0.15,1), foreground_color=NEON_PINK, cursor_color=NEON_CYAN)
            vel_in.bind(on_text_validate=lambda inst, i=idx: self._update_curve_vel(i, inst.text))
            vel_in.bind(focus=lambda inst, focused, i=idx: (not focused) and self._update_curve_vel(i, inst.text))
            ratio_sp = Spinner(text=str(c.step_ratio), values=("1","2","3","4","6"),
                               size_hint_y=None, height=28, size_hint_x=None, width=36,
                               background_color=(0.05,0.08,0.15,1), color=NEON_CYAN)
            ratio_sp.bind(text=lambda sp, v, i=idx: setattr(self.graph.curves[i], 'step_ratio', int(v)))
            ch_sp = Spinner(text=f"ch{c.channel}", values=[f"ch{i}" for i in range(16)],
                            size_hint_y=None, height=28, size_hint_x=None, width=40,
                            background_color=(0.05,0.08,0.15,1), color=NEON_PINK)
            ch_sp.bind(text=lambda sp, v, i=idx: setattr(self.graph.curves[i], 'channel', int(v.replace('ch',''))))
            rm = Button(text="X", size_hint_y=None, height=28, size_hint_x=None, width=24,
                        background_normal="", background_color=(0.3,0.05,0.05,1), color=ERROR_RED)
            rm.bind(on_release=lambda _, i=idx: self._remove_curve(i))
            self.curve_grid.add_widget(sw); self.curve_grid.add_widget(name_in)
            self.curve_grid.add_widget(expr_in); self.curve_grid.add_widget(gate_in)
            self.curve_grid.add_widget(vel_in); self.curve_grid.add_widget(ratio_sp)
            self.curve_grid.add_widget(ch_sp); self.curve_grid.add_widget(rm)

    def _update_curve_expr(self, idx, text):
        if not (0 <= idx < len(self.graph.curves)): return
        new = text.strip()
        if not new: return
        self.graph.curves[idx].set_expr(new, self.graph.curves)
        self.graph._scan_params()
        self._refresh_params()
        self.schedule_generate()

    def _update_curve_gate(self, idx, text):
        if not (0 <= idx < len(self.graph.curves)): return
        self.graph.curves[idx].gate = text.strip()
        try: self.graph.curves[idx].gate_code = compile(text.strip() or "1", "<string>", "eval")
        except: self.graph.curves[idx].gate_code = compile("1", "<string>", "eval")
        self.schedule_generate()

    def _update_curve_vel(self, idx, text):
        if not (0 <= idx < len(self.graph.curves)): return
        v = text.strip()
        self.graph.curves[idx].vel = v
        try: self.graph.curves[idx].vel_code = compile(v, "<string>", "eval") if v else None
        except: self.graph.curves[idx].vel_code = None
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
        self.graph._scan_params()
        self._refresh_params()
        self.schedule_generate()

    def _remove_curve(self, idx):
        if 0 <= idx < len(self.graph.curves):
            with self.graph.curves_lock:
                self.graph.curves.pop(idx)
            self._refresh_curve_list()
            for c in self.graph.curves:
                c.set_expr(c.expr, self.graph.curves)
            self.graph._scan_params()
            self._refresh_params()
            self.schedule_generate()

    def _bpm_changed(self, *_):
        try: v = float(self.bpm_in.text.strip()); self.graph.bpm = max(1.0, v); self.schedule_generate()
        except: pass

    def _beats_changed(self, spinner, text):
        try: v = int(text); self.graph.beats_per_measure = max(1, v); self.schedule_generate()
        except: pass

    def _on_z_change(self, inst, value):
        self.graph.z_value = value
        self.z_label.text = f"{value:.1f}"
        self.schedule_generate()

    def toggle_polar(self, *_):
        self.graph.is_polar = not self.graph.is_polar
        for c in self.graph.curves:
            c.set_expr(c.expr, self.graph.curves)
        self._refresh_curve_list()
        self.schedule_generate()

    def toggle_play(self, *_):
        self.graph.play = (self.play_btn.state == "down")

    def _refresh_midi_ports(self):
        try:
            import mido
            ports = mido.get_output_names()
            self.port_spinner.values = ports if ports else ["(no ports)"]
            if ports and not self._midi_port_name:
                self._midi_port_name = ports[0]
                self.port_spinner.text = ports[0]
        except:
            self.port_spinner.values = ["(install mido)"]

    def schedule_generate(self, delay=0.05):
        if getattr(self, "_pending_gen", None) is not None:
            try: Clock.unschedule(self._pending_gen)
            except: pass
        self._pending_gen = Clock.schedule_once(lambda dt: self.generate(), delay)

    def generate(self):
        self._pending_gen = None
        bpm_raw = self.bpm_in.text.strip()
        bpm_expr = expand_auto(bpm_raw)
        try: bpm = float(eval(bpm_expr, {"t": 0, **safe})) if bpm_expr else float(bpm_raw)
        except: bpm = 60.0
        beats = int(self.beats_sp.text)
        subdiv = int(self.sub_sp.text)
        density_raw = self.density_auto_in.text.strip() if hasattr(self, 'density_auto_in') and self.density_auto_in.text.strip() else ""
        density_expr = expand_auto(density_raw)
        if density_expr:
            try: density = float(clamp(eval(density_expr, {"t": 0, **safe}), 0, 1))
            except: density = float(self.density.value)
        else:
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
        t = self.graph.live_time if self._live_running else self.graph.beat_time
        ctx = self.graph._build_curve_context()
        seq = []
        def _density_at(i, t):
            if density_expr:
                try: return float(clamp(eval(density_expr, {"t": t, "i": i, **safe}), 0, 1))
                except: return float(self.density.value)
            return density
        if mapping == "Multi":
            for i, x in enumerate(xs):
                if random.random() > _density_at(i, t): continue
                swing_offset = (swing * step_dur) if (i % 2 == 1) else 0.0
                time_abs = i * step_dur + swing_offset
                for curve in self.graph.curves:
                    if curve.step_ratio > 1 and (i % curve.step_ratio) != 0: continue
                    if curve.eval_gate(x, t, i, ctx) <= 0: continue
                    y = curve.eval(x, t, ctx)
                    yn = (y - CART_Y_MIN) / float(CART_Y_MAX - CART_Y_MIN)
                    yn = clamp(yn, 0.0, 1.0)
                    midi_f = min_m + yn * (max_m - min_m)
                    midi = int(round(midi_f))
                    vel = curve.eval_vel(x, t, y, yn, ctx)
                    dur = max(0.02, step_dur * (0.25 + 0.75 * yn))
                    if quantize and scale_name in SCALES:
                        midi = quantize_midi(midi, SCALES[scale_name])
                    seq.append({"time": round(time_abs, 4), "note": int(midi), "dur": round(dur, 4), "vel": int(vel), "step": i, "ch": curve.channel, "cid": curve.id})
        else:
            for i, x in enumerate(xs):
                if random.random() > _density_at(i, t): continue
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
                seq.append({"time": round(time_abs, 4), "note": int(midi), "dur": round(dur, 4), "vel": int(vel), "step": i, "ch": 0, "cid": 0})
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
            cmap = {c.id: c.color for c in self.graph.curves}
            cmap[0] = (0.2, 0.9, 1, 0.95)
            for ev in seq:
                x_rel = (ev['time'] % measure) / measure
                ex = self.roll.x + x_rel * w
                ny = (ev['note'] - min_n) / max(1, (max_n - min_n))
                ey = self.roll.y + ny * h
                ew = max(2, (ev['dur'] / measure) * w)
                eh = max(4, 0.9 * h / max(1, (max_n - min_n)))
                col = cmap.get(ev.get("cid", 0), (0.2, 0.9, 1, 0.95))
                Color(*col[:3], 0.85)
                Rectangle(pos=(ex, ey), size=(ew, eh))
            phase = ((self.graph.live_time if self._live_running else self.graph.beat_time) % measure) / measure
            Color(*NEON_YELLOW)
            Line(points=[self.roll.x + phase * w, self.roll.y, self.roll.x + phase * w, self.roll.top], width=1.6)

    def export_csv(self):
        try:
            if not getattr(self, "sequence", []):
                self._popup("Generate a sequence first (click GEN).")
                return
            fname = f"sequence_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
            with open(fname, "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(["time_s", "note", "dur_s", "vel", "step", "ch"])
                for e in self.sequence:
                    w.writerow([e["time"], e["note"], e["dur"], e["vel"], e["step"], e.get("ch", 0)])
            self._popup(f"Exported: {os.path.abspath(fname)}")
        except Exception as ex:
            self._popup(f"CSV export error: {ex}")

    def export_midi(self):
        try:
            import mido
        except:
            self._popup("Install mido: pip install mido")
            return
        try:
            if not getattr(self, "sequence", []):
                self._popup("Generate a sequence first (click GEN).")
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
                ch = e.get("ch", 0)
                events.append(("on", start_tick, e["note"], e["vel"], ch))
                events.append(("off", start_tick + length_tick, e["note"], 0, ch))
            events.sort(key=lambda a: a[1])
            last = 0
            for ev in events:
                typ, tick, note, vel, ch = ev
                dt = tick - last; last = tick
                if typ == "on":
                    track.append(mido.Message('note_on', note=note, velocity=vel, time=dt, channel=ch))
                else:
                    track.append(mido.Message('note_off', note=note, velocity=vel, time=dt, channel=ch))
            fname = f"sequence_{datetime.now().strftime('%Y%m%d_%H%M%S')}.mid"
            mid.save(fname)
            self._popup(f"MIDI exported: {os.path.abspath(fname)}")
        except Exception as ex:
            self._popup(f"MIDI export error: {ex}")

    def _toggle_live(self, *_):
        if self._live_thread and self._live_thread.is_alive():
            self._live_running = False
            self._all_notes_off()
            self.play_seq_btn.text = "LIVE"
            self.play_seq_btn.background_color = (0.1,0.5,0.2,1)
        else:
            if not self.graph.curves:
                self._popup("Add at least one curve first.")
                return
            try: import mido
            except:
                self._popup("Install mido: pip install mido")
                return
            ports = mido.get_output_names()
            chosen = self._midi_port_name or (ports[0] if ports else None)
            if not chosen:
                self._popup("No MIDI port found. Run loopMIDI first.")
                return
            self._live_running = True
            self._live_paused = False
            self.graph.live_step = 0
            self.graph.live_time = 0.0
            self.graph.live_active_notes.clear()
            self.play_seq_btn.text = "STOP"
            self.play_seq_btn.background_color = (0.5,0.1,0.1,1)
            self._live_thread = threading.Thread(target=self._run_live, args=(chosen,), daemon=True)
            self._live_thread.start()

    def _run_live(self, port_name):
        import mido
        try:
            outport = mido.open_output(port_name)
        except Exception as ex:
            Clock.schedule_once(lambda dt: self._popup(f"MIDI port error: {ex}"), 0)
            Clock.schedule_once(lambda dt: self._reset_live_btn(), 0)
            return
        try:
            step_start = time.time()
            while self._live_running:
                if self._live_paused:
                    time.sleep(0.05)
                    step_start = time.time()
                    continue
                bpm_raw = self.bpm_in.text.strip()
                bpm_expr = expand_auto(bpm_raw)
                try: bpm = float(eval(bpm_expr, {"t": self.graph.live_time, **safe})) if bpm_expr else float(bpm_raw)
                except: bpm = 60.0
                subdiv = int(self.sub_sp.text)
                step_dur = (60.0 / max(bpm, 1)) / max(subdiv, 1)
                step = self.graph.live_step
                total_steps = int(self.beats_sp.text) * subdiv
                x = CART_X_MIN + (step % max(total_steps, 1)) * (CART_X_MAX - CART_X_MIN) / max(total_steps, 1)
                swing = float(self.swing.value)
                swing_offset = (swing * step_dur) if (step % 2 == 1) else 0.0
                t = self.graph.live_time + swing_offset
                min_m = int(self.min_s.value); max_m = int(self.max_s.value)
                quantize = bool(self.quant_cb.active); scale_name = self.scale_sp.text
                density_raw = getattr(self, 'density_auto_in', None)
                density_raw = density_raw.text.strip() if density_raw else ""
                density_expr = expand_auto(density_raw)
                density_val = float(self.density.value)
                if density_expr:
                    try: density_val = float(clamp(eval(density_expr, {"t": t, "i": step, **safe}), 0, 1))
                    except: pass
                if random.random() > density_val:
                    self.graph.live_step += 1
                    self.graph.live_time = step * step_dur
                    with self.graph.curves_lock:
                        self._send_off_expired(outport)
                else:
                    with self.graph.curves_lock:
                        curves = list(self.graph.curves)
                        ctx = self.graph._build_curve_context()
                    for curve in curves:
                        if curve.step_ratio > 1 and (step % curve.step_ratio) != 0:
                            continue
                        if curve.eval_gate(x, t, step, ctx) <= 0:
                            continue
                        y = curve.eval(x, t, ctx)
                        yn = clamp((y - CART_Y_MIN) / (CART_Y_MAX - CART_Y_MIN), 0, 1)
                        midi_f = min_m + yn * (max_m - min_m)
                        midi = int(round(midi_f))
                        vel = curve.eval_vel(x, t, y, yn, ctx)
                        dur = max(0.02, step_dur * (0.25 + 0.75 * yn))
                        if quantize and scale_name in SCALES:
                            midi = quantize_midi(midi, SCALES[scale_name])
                        try:
                            outport.send(mido.Message('note_on', note=int(midi), velocity=int(vel), channel=curve.channel))
                        except: pass
                        with self.graph.curves_lock:
                            self.graph.live_active_notes[(int(midi), curve.channel)] = t + dur
                    self.graph.live_step += 1
                    self.graph.live_time = step * step_dur
                    with self.graph.curves_lock:
                        self._send_off_expired(outport)
                # drift-corrected sleep
                step_start += step_dur
                sleep_time = step_start - time.time()
                if sleep_time > 0.001:
                    time.sleep(sleep_time)
                elif sleep_time < -step_dur:
                    step_start = time.time()
        finally:
            self._all_notes_off_via(outport)
            try: outport.close()
            except: pass
            Clock.schedule_once(lambda dt: self._reset_live_btn(), 0)

    def _send_off_expired(self, outport):
        now = self.graph.live_time
        expired = [(n, ch) for (n, ch), end in self.graph.live_active_notes.items() if end <= now]
        for n, ch in expired:
            try:
                outport.send(mido.Message('note_off', note=n, velocity=0, channel=ch))
            except: pass
            del self.graph.live_active_notes[(n, ch)]

    def _all_notes_off(self):
        try:
            import mido
            ports = mido.get_output_names()
            chosen = self._midi_port_name or (ports[0] if ports else None)
            if not chosen: return
            outport = mido.open_output(chosen)
            with self.graph.curves_lock:
                for n, ch in list(self.graph.live_active_notes.keys()):
                    outport.send(mido.Message('note_off', note=n, velocity=0, channel=ch))
                self.graph.live_active_notes.clear()
            outport.close()
        except: pass

    def _all_notes_off_via(self, outport):
        with self.graph.curves_lock:
            for n, ch in list(self.graph.live_active_notes.keys()):
                try:
                    outport.send(mido.Message('note_off', note=n, velocity=0, channel=ch))
                except: pass
            self.graph.live_active_notes.clear()

    def _reset_live_btn(self):
        self._live_running = False
        self.play_seq_btn.text = "LIVE"
        self.play_seq_btn.background_color = (0.1,0.5,0.2,1)

    def _save_patch(self, *_):
        from kivy.uix.textinput import TextInput
        from kivy.uix.popup import Popup
        content = BoxLayout(orientation="vertical", spacing=10, padding=10)
        inp = TextInput(text="my_patch", multiline=False,
                        background_color=(0.05,0.08,0.15,1), foreground_color=TEXT_COLOR, cursor_color=NEON_CYAN)
        content.add_widget(inp)
        btn_box = BoxLayout(size_hint_y=None, height=36, spacing=6)
        def do_save(_):
            name = inp.text.strip()
            if not name:
                return
            os.makedirs("patches", exist_ok=True)
            path = os.path.join("patches", name if name.endswith(".json") else name + ".json")
            try:
                data = {"curves": [{"expr": c.expr, "name": c.name, "color": list(c.color), "channel": c.channel,
                                    "gate": c.gate, "vel": c.vel, "step_ratio": c.step_ratio}
                                   for c in self.graph.curves],
                        "params": dict(self.graph.user_params),
                        "polar": self.graph.polar_mode,
                        "bpm": self.bpm_in.text, "beats": self.beats_in.text,
                        "subdiv": self.subdiv_in.text, "density": self.density_in.text,
                        "swing": self.swing_in.text, "map": self.map_spinner.text,
                        "range": [self.graph.range_n, self.graph.range_p]}
                with open(path, "w") as f:
                    json.dump(data, f, indent=2)
                popup.dismiss()
                self._popup(f"Saved: {path}")
            except Exception as ex:
                self._popup(f"Save failed: {ex}")
        save_btn = Button(text="SAVE", background_normal="", background_color=(0.1,0.3,0.1,1), color=NEON_CYAN, bold=True)
        save_btn.bind(on_release=do_save)
        cancel_btn = Button(text="CANCEL", background_normal="", background_color=(0.3,0.1,0.1,1), color=NEON_CYAN, bold=True)
        cancel_btn.bind(on_release=lambda *_: popup.dismiss())
        btn_box.add_widget(save_btn); btn_box.add_widget(cancel_btn)
        content.add_widget(btn_box)
        popup = Popup(title="SAVE PATCH", content=content, size_hint=(None,None), size=(400,180),
                      background_color=(0.05,0.08,0.15,1))
        popup.open()

    def _load_patch(self, *_):
        from kivy.uix.popup import Popup
        os.makedirs("patches", exist_ok=True)
        files = sorted([f for f in os.listdir("patches") if f.endswith(".json")])
        if not files:
            self._popup("No patches in patches/")
            return
        content = BoxLayout(orientation="vertical", spacing=10, padding=10)
        spinner = Spinner(text=files[0], values=files, size_hint_y=None, height=36,
                          background_color=(0.05,0.08,0.15,1), color=NEON_CYAN)
        content.add_widget(spinner)
        btn_box = BoxLayout(size_hint_y=None, height=36, spacing=6)
        def do_load(_):
            path = os.path.join("patches", spinner.text)
            try:
                with open(path) as f:
                    data = json.load(f)
                with self.graph.curves_lock:
                    self.graph.curves.clear()
                    for cd in data.get("curves", []):
                        c = Curve(expr=cd["expr"], name=cd.get("name",""),
                                  color=[max(0,min(1,v)) for v in cd.get("color",[0.1,0.6,1,1])],
                                  channel=cd.get("channel", 0),
                                  gate=cd.get("gate", "1"),
                                  vel=cd.get("vel", ""),
                                  step_ratio=cd.get("step_ratio", 1))
                        c.set_expr(c.expr, self.graph.curves)
                        self.graph.curves.append(c)
                if "polar" in data:
                    self.graph.polar_mode = data["polar"]
                    self.polar_btn.state = "down" if data["polar"] else "normal"
                if "bpm" in data: self.bpm_in.text = data["bpm"]
                if "beats" in data: self.beats_in.text = data["beats"]
                if "subdiv" in data: self.subdiv_in.text = data["subdiv"]
                if "density" in data: self.density_in.text = data["density"]
                if "swing" in data: self.swing_in.text = data["swing"]
                if "map" in data: self.map_spinner.text = data["map"]
                if "range" in data:
                    self.graph.range_n, self.graph.range_p = data["range"]
                    self.graph.range_p = max(1, self.graph.range_p)
                self.graph.user_params = dict(data.get("params", {}))
                self._refresh_curve_list()
                self.graph._scan_params()
                self._refresh_params()
                self.schedule_generate()
                popup.dismiss()
                self._popup(f"Loaded: {path}")
            except Exception as ex:
                self._popup(f"Load failed: {ex}")
        load_btn = Button(text="LOAD", background_normal="", background_color=(0.1,0.3,0.1,1), color=NEON_CYAN, bold=True)
        load_btn.bind(on_release=do_load)
        cancel_btn = Button(text="CANCEL", background_normal="", background_color=(0.3,0.1,0.1,1), color=NEON_CYAN, bold=True)
        cancel_btn.bind(on_release=lambda *_: popup.dismiss())
        btn_box.add_widget(load_btn); btn_box.add_widget(cancel_btn)
        content.add_widget(btn_box)
        popup = Popup(title="LOAD PATCH", content=content, size_hint=(None,None), size=(400,180),
                      background_color=(0.05,0.08,0.15,1))
        popup.open()

    def _refresh_params(self):
        self.params_box.clear_widgets()
        params = self.graph.user_params
        if not params:
            self.params_box.add_widget(Label(text="(none — type a name in expr)", size_hint_y=None, height=18,
                                              color=TEXT_COLOR))
            return
        for name in sorted(params):
            row = BoxLayout(size_hint_y=None, height=28, spacing=6)
            lbl = Label(text=name, size_hint_x=0.2, color=NEON_PINK, bold=True)
            val = Label(text=f"{params[name]:.1f}", size_hint_x=None, width=36, color=TEXT_COLOR)
            sl = Slider(min=-100, max=100, value=params[name], size_hint_x=0.7)
            def make_callback(n):
                return lambda inst, v: self._on_param_change(n, v)
            sl.bind(value=make_callback(name), )
            sl.bind(value=lambda inst, v, lbl=val: setattr(lbl, 'text', f"{v:.1f}"))
            row.add_widget(lbl); row.add_widget(sl); row.add_widget(val)
            self.params_box.add_widget(row)

    def _on_param_change(self, name, value):
        self.graph.user_params[name] = value
        self.schedule_generate()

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

    def on_stop(self):
        if hasattr(self.root, '_live_running'):
            self.root._live_running = False
            self.root._all_notes_off()

if __name__ == "__main__":
    CurveArrangerApp().run()
