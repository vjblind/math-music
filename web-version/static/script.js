const CART_X_MIN = -32, CART_X_MAX = 32;
const CART_Y_MIN = -127, CART_Y_MAX = 127;
let curves = [
    { id: 0, name: "lead", expr: "50*sin(x-4*t)", color: "#00ffd5" },
    { id: 1, name: "bass", expr: "50*cos(x-3*t)", color: "#ff33cc" }
];
let nextId = 2;
let sequence = [];
let t = 0, playing = true, isPolar = false;

const graph = document.getElementById('graph');
const ctx = graph.getContext('2d');
const rollCanvas = document.getElementById('piano-roll');
const rollCtx = rollCanvas.getContext('2d');

function resize() {
    graph.width = graph.parentElement.clientWidth;
    graph.height = graph.parentElement.clientHeight;
    rollCanvas.width = rollCanvas.parentElement.clientWidth;
    rollCanvas.height = rollCanvas.parentElement.clientHeight;
}
window.addEventListener('resize', resize);
setTimeout(resize, 50);

function mapCart(x, y, w, h) {
    const pad = 20;
    const pw = w - 2 * pad, ph = h - 2 * pad;
    return {
        x: pad + ((x - CART_X_MIN) / (CART_X_MAX - CART_X_MIN)) * pw,
        y: pad + ((y - CART_Y_MIN) / (CART_Y_MAX - CART_Y_MIN)) * ph
    };
}

function evalCurve(expr, x, tVal) {
    try {
        const fn = new Function('x', 't', 'Math', 'return ' + expr);
        return fn(x, tVal, Math);
    } catch { return 0; }
}

let cachedCurveData = null;
let evalTimer = null;

function scheduleEval() {
    if (evalTimer) clearTimeout(evalTimer);
    evalTimer = setTimeout(fetchCurveData, 100);
}

async function fetchCurveData() {
    try {
        const resp = await fetch('/eval-curves', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({ curves, t })
        });
        cachedCurveData = await resp.json();
    } catch {}
}

async function drawGraph() {
    const w = graph.width, h = graph.height;
    ctx.clearRect(0, 0, w, h);

    ctx.fillStyle = '#0a0d16';
    ctx.fillRect(0, 0, w, h);

    ctx.fillStyle = '#151e2e';
    for (let x = 0; x < w; x += 28)
        for (let y = 0; y < h; y += 28)
            ctx.fillRect(x, y, 2, 2);

    if (!cachedCurveData) { await fetchCurveData(); return; }

    const period = 60 / Math.max(1, parseFloat(document.getElementById('bpm').value) || 60);
    const beats = parseInt(document.getElementById('beats').value) || 4;
    const measureLen = beats * period;
    const phase = (t % measureLen) / measureLen;
    const xPlay = CART_X_MIN + phase * (CART_X_MAX - CART_X_MIN);

    for (let ci = 0; ci < cachedCurveData.length; ci++) {
        const cd = cachedCurveData[ci];
        if (!cd.points) continue;

        ctx.beginPath();
        ctx.strokeStyle = cd.color || '#00ffd5';
        ctx.lineWidth = 1.4;
        for (let i = 0; i < cd.points.length; i++) {
            const p = mapCart(cd.points[i].x, cd.points[i].y, w, h);
            if (i === 0) ctx.moveTo(p.x, p.y);
            else ctx.lineTo(p.x, p.y);
        }
        ctx.stroke();

        // red dots
        const dotXs = 8;
        for (let i = 0; i < dotXs; i++) {
            const dx = CART_X_MIN + (i / (dotXs - 1)) * (CART_X_MAX - CART_X_MIN);
            const dy = evalCurve(curves[ci]?.expr || "0", dx, t);
            const p = mapCart(dx, dy, w, h);
            const s = 3 + 2 * Math.sin(2 * Math.PI * (phase * 2 + i / dotXs));
            ctx.fillStyle = '#ff4d6d';
            ctx.beginPath();
            ctx.arc(p.x, p.y, s, 0, 2 * Math.PI);
            ctx.fill();
        }

        // playhead dot
        if (curves[ci]) {
            const yPlay = evalCurve(curves[ci].expr, xPlay, t);
            const pp = mapCart(xPlay, yPlay, w, h);
            ctx.fillStyle = '#ffd24d';
            ctx.beginPath();
            ctx.arc(pp.x, pp.y, 5, 0, 2 * Math.PI);
            ctx.fill();
        }
    }

    // playhead line
    ctx.strokeStyle = '#ffd24d';
    ctx.lineWidth = 1.5;
    ctx.globalAlpha = 0.5;
    const ph = mapCart(xPlay, 0, w, h);
    ctx.beginPath();
    ctx.moveTo(ph.x, 20);
    ctx.lineTo(ph.x, h - 20);
    ctx.stroke();
    ctx.globalAlpha = 1;
}
let animFrame = null;
function animate() {
    if (playing) t += 1/60;
    drawGraph();
    drawPianoRoll();
    animFrame = requestAnimationFrame(animate);
}
animate();

function drawPianoRoll() {
    const w = rollCanvas.width, h = rollCanvas.height;
    rollCtx.clearRect(0, 0, w, h);
    rollCtx.fillStyle = '#0a0d16';
    rollCtx.fillRect(0, 0, w, h);
    rollCtx.fillStyle = '#151e2e';
    for (let x = 0; x < w; x += 28)
        for (let y = 0; y < h; y += 28)
            rollCtx.fillRect(x, y, 1.5, 1.5);

    if (!sequence.length) return;
    const notes = sequence.map(e => e.note);
    const minN = Math.min(...notes) - 2, maxN = Math.max(...notes) + 2;
    const range = Math.max(1, maxN - minN);
    const bpm = parseFloat(document.getElementById('bpm').value) || 60;
    const beats = parseInt(document.getElementById('beats').value) || 4;
    const measure = beats * (60 / bpm);

    for (const ev of sequence) {
        const xRel = (ev.time % measure) / measure;
        const ex = xRel * w;
        const ny = (ev.note - minN) / range;
        const ey = ny * h;
        const ew = Math.max(2, (ev.dur / measure) * w);
        const eh = Math.max(3, 0.9 * h / range);
        rollCtx.fillStyle = 'rgba(0,255,213,0.85)';
        rollCtx.fillRect(ex, ey, ew, eh);
    }
    const phase = (t % measure) / measure;
    rollCtx.strokeStyle = '#ffd24d';
    rollCtx.lineWidth = 1.5;
    rollCtx.beginPath();
    rollCtx.moveTo(phase * w, 0);
    rollCtx.lineTo(phase * w, h);
    rollCtx.stroke();
}

// --- Curve list ---
function renderCurveList() {
    const list = document.getElementById('curve-list');
    list.innerHTML = '';
    for (let i = 0; i < curves.length; i++) {
        const c = curves[i];
        const row = document.createElement('div');
        row.className = 'curve-row';
        row.style.borderLeftColor = c.color;

        const badge = document.createElement('span');
        badge.className = 'id-badge';
        badge.style.background = c.color;
        badge.textContent = c.id;
        row.appendChild(badge);

        const nameIn = document.createElement('input');
        nameIn.className = 'name-input';
        nameIn.value = c.name;
        nameIn.addEventListener('change', () => {
            curves[i].name = nameIn.value;
            scheduleEval();
        });
        row.appendChild(nameIn);

        const exprIn = document.createElement('input');
        exprIn.className = 'expr-input';
        exprIn.value = c.expr;
        exprIn.addEventListener('change', () => {
            curves[i].expr = exprIn.value;
            scheduleEval();
        });
        row.appendChild(exprIn);

        const rm = document.createElement('span');
        rm.className = 'rm-btn';
        rm.textContent = 'X';
        rm.addEventListener('click', () => {
            curves.splice(i, 1);
            renderCurveList();
            scheduleEval();
        });
        row.appendChild(rm);

        list.appendChild(row);
    }
}

document.getElementById('add-btn').addEventListener('click', () => {
    const input = document.getElementById('new-expr');
    const expr = input.value.trim();
    if (!expr) return;
    curves.push({ id: nextId++, name: `C${nextId - 1}`, expr, color: `hsl(${Math.random() * 360}, 100%, 60%)` });
    input.value = '';
    renderCurveList();
    scheduleEval();
});

document.getElementById('polar-btn').addEventListener('click', function() {
    isPolar = !isPolar;
    this.classList.toggle('active');
    scheduleEval();
});

document.getElementById('play-btn').addEventListener('click', function() {
    playing = !playing;
    this.classList.toggle('active');
});

document.getElementById('gen-btn').addEventListener('click', generate);

async function generate() {
    const resp = await fetch('/generate', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
            curves, t,
            bpm: parseFloat(document.getElementById('bpm').value) || 60,
            beats: parseInt(document.getElementById('beats').value) || 4,
            subdiv: parseInt(document.getElementById('subdiv').value) || 4,
            density: parseFloat(document.getElementById('density').value) || 0.9,
            swing: parseFloat(document.getElementById('swing').value) || 0,
            minMidi: parseInt(document.getElementById('min-midi').value) || 48,
            maxMidi: parseInt(document.getElementById('max-midi').value) || 84,
            scale: document.getElementById('scale').value,
            quantize: document.getElementById('quantize').checked,
            mapping: document.getElementById('mapping').value
        })
    });
    const data = await resp.json();
    sequence = data.sequence || [];
    renderSequence();
}

function renderSequence() {
    const div = document.getElementById('sequence');
    div.innerHTML = '';
    if (!sequence.length) {
        div.innerHTML = '<div class="ev">(empty)</div>';
        return;
    }
    for (const ev of sequence) {
        const el = document.createElement('div');
        el.className = 'ev';
        el.textContent = `${ev.time.toFixed(3)}s  n:${String(ev.note).padStart(3)}  d:${ev.dur.toFixed(3)}s  v:${ev.vel}`;
        div.appendChild(el);
    }
}

document.getElementById('csv-btn').addEventListener('click', async () => {
    if (!sequence.length) return;
    const resp = await fetch('/export-csv', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ sequence })
    });
    const data = await resp.json();
    if (data.file) {
        const a = document.createElement('a');
        a.href = data.file; a.download = '';
        a.click();
    }
});

document.getElementById('midi-btn').addEventListener('click', async () => {
    if (!sequence.length) return;
    const resp = await fetch('/export-midi', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
            sequence,
            bpm: parseFloat(document.getElementById('bpm').value) || 60
        })
    });
    const data = await resp.json();
    if (data.file) {
        const a = document.createElement('a');
        a.href = data.file; a.download = '';
        a.click();
    }
});

// Auto-gen on param change
document.querySelectorAll('#params input, #params select').forEach(el => {
    el.addEventListener('change', () => {
        scheduleEval();
        generate();
    });
});

renderCurveList();
generate();
