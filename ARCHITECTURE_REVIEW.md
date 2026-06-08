# ARCHITECTURE REVIEW & PRODUCTION BLUEPRINT

*A ruthless code review of the Curve Arranger codebase, as of June 2026.*

---

## Architectural Flaws & Code Smells

### 1. The Monolithic God-Object Pattern

UI layer (`MainScreen`, `GraphWidget`) is completely fused with business logic (math evaluation, sequencing, file I/O).

- **The Issue:** `MainScreen` handles button clicks, manages sequences, computes MIDI ticks, formats strings, and spins up popups.
- **The Consequence:** Violates the **Single Responsibility Principle**. Swapping Kivy for another framework, or writing unit tests for the generation logic, requires spinning up a mock GUI context.

### 2. Brittle Parsing via Regular Expressions

Using `re.sub` in `preprocess_expr` to inject contexts or handle curve cross-references is fragile.

```python
s = re.sub(r'\bC(\d+)\b(?!\s*\()', r'C\1(x)', s)
```

- **The Issue:** If a user names a curve `cos_wave` or a variable contains `C` followed by digits, the regex blindly mutates it. No semantic awareness of operators, precedence, or scope.

### 3. The `eval()` Security and Stability Trap

Even with pre-compilation via `compile()`, `eval()` runs with an open-ended context.

- **The Issue:** `eval()` is slow and brittle. Division by zero, invalid numpy shapes, or infinite loops crash or hang the UI thread. No sandboxed execution boundaries exist.

---

## Performance Bottlenecks

### 1. CPU Churn in the 60 FPS UI Thread

`GraphWidget._update` runs at 60 Hz. Every frame it:
- Rebuilds a dict of lambdas (`_build_curve_context`)
- Allocates `np.linspace` dynamically
- Calls `eval()` 600× per curve, 60× per second

**The Math:** 4 curves × 600 points × 60 FPS = **144,000 `eval()` calls/second** on the GUI thread.

**The Bottleneck:** Python's GIL + 144k dynamic evaluations = UI frame rate tanks with more curves or during slider interaction.

### 2. Micro-Allocation and GC Churn

`pts = []` + `pts.extend(...)` + `np.linspace(...)` every 16.6ms triggers unpredictable garbage collection, causing stutters in frame rate and MIDI timing.

---

## Conceptual Space-Time Bug

```python
xs = np.linspace(CART_X_MIN, CART_X_MAX, total_steps, endpoint=False)
t = self.graph.beat_time
# ...
for i, x in enumerate(xs):
    y = curve.eval(x, t, ctx)
    time_abs = i * step_dur
```

**The Flaw:** `Generate` freezes `t` at the current playback moment, then maps spatial `xs` to musical steps. If `x` represents future time, what does `t` in `50*sin(x-4*t)` mean? The sequence is a frozen snapshot of a moving wave. For evolving musical phrases, evaluation should use independent variables advancing with the musical clock.

---

## Production-Grade Blueprint

```
+-------------------------------------------------------------+
|                         GUI LAYER                           |
|        (Kivy / PySide6 / Custom Canvas Engine)              |
+-------------------------------------------------------------+
                               |  Dispatches User Input / Actions
                               v
+-------------------------------------------------------------+
|                    STATE MANAGER / CORE                     |
|         (BPM Engine, Playback Head, Routing Matrix)          |
+-------------------------------------------------------------+
                               |  Offloads heavy math routines
                               v
+-------------------------------------------------------------+
|                    BACKGROUND WORKER THREAD                 |
|  - AST Math Parser (SymPy / Exprtk)                         |
|  - Vectorized Numpy Evaluator (0 eval() calls)              |
+-------------------------------------------------------------+
                               |  Pushes calculated points/notes
                               v
+-------------------------------------------------------------+
|                     AUDIO / MIDI ENGINE                     |
+-------------------------------------------------------------+
```

### 1. Vectorize the Math Engine

Kill the `for` loops. Use numpy vectorization. Parse user expressions via **AST** (`ast` module, `numexpr`, `SymPy`) into vectorized lambdas.

```python
y_array = np.sin(xs)  # One call, native C speed, no Python loops
```

### 2. AST-Based Number Theory & Modular Suite

Replace regex with an AST whitelist parser. Parse `prime(x) * C1(x)` into an abstract tree:
- If node is `C1`, look up the pre-calculated buffer for Curve 1
- Pre-compute primes as a bitarray for O(1) lookups
- Run chaotic systems (Logistic Map, etc.) in isolated generator loops

### 3. MVC Decoupling

- **Model:** Raw params (BPM, formulas, note arrays) — zero Kivy awareness
- **Controller:** Playback clock, generation triggers, background `threading`/`multiprocessing` worker
- **View:** Pure rendering from data buffers

### 4. Modulation Matrix UI

Replace the `map_spinner` with a matrix grid:

| Source | Target | Amount |
|--------|--------|--------|
| Curve_0 (Lead) | MIDI Pitch | 100% |
| Curve_1 (Bass) | Velocity | 45% |
| Curve_2 (Prime) | Gate Duration | 80% |

Enables complex polyphonic multi-channel generative music instead of single averaged pitch sequences.
