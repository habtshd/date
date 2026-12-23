// Sound made in the browser — no audio files to download. The voices are modelled on Ethiopian
// instruments: krar (plucked lyre), kebero (drum), washint (flute), clapping and እልልታ.
// Notes come from the pentatonic qenet: tizita for joy, its minor form for loss.
const TIZITA = [262, 294, 330, 392, 440, 523, 587, 659, 784, 880];
const MINOR = [262, 294, 311, 392, 415];
const VOLUME = 0.15; // music and effects in both games: 1 is full loudness
export function createSfx() {
  let ctx = null;
  let bus = null;
  let muted = false;
  try { muted = localStorage.getItem('agar_mute') === '1'; } catch (_) {}
  const on = () => {
    if (muted) return null;
    if (!ctx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return null;
      try { ctx = new AC(); } catch (_) { return null; }
      bus = ctx.createGain();
      bus.gain.value = 0.9;
      const limit = ctx.createDynamicsCompressor(); // drums, claps and እልልታ stack up
      bus.connect(limit);
      // Overall loudness. It sits after the limiter, which would otherwise boost a quiet mix back up.
      const master = ctx.createGain();
      master.gain.value = VOLUME;
      limit.connect(master);
      master.connect(ctx.destination);
    }
    if (ctx.state === 'suspended') ctx.resume().catch(() => {});
    return ctx;
  };
  const tone = (f, d, type = 'sine', vol = 0.08, endF = null, delay = 0) => {
    const c = on();
    if (!c) return;
    const t0 = c.currentTime + delay;
    const o = c.createOscillator();
    const g = c.createGain();
    o.type = type;
    o.frequency.setValueAtTime(f, t0);
    if (endF) o.frequency.exponentialRampToValueAtTime(endF, t0 + d);
    g.gain.setValueAtTime(0.0001, t0);
    g.gain.exponentialRampToValueAtTime(vol, t0 + 0.012);
    g.gain.exponentialRampToValueAtTime(0.0001, t0 + d);
    o.connect(g);
    g.connect(bus);
    o.start(t0);
    o.stop(t0 + d + 0.03);
  };
  // A sung or blown note whose pitch wavers `rate` times a second by `depth` Hz.
  const voice = (f, d, delay, vol, rate, depth, endF = f) => {
    const c = on();
    if (!c) return;
    const t0 = c.currentTime + delay;
    const o = c.createOscillator();
    const lfo = c.createOscillator();
    const amount = c.createGain();
    const g = c.createGain();
    o.type = 'triangle';
    o.frequency.setValueAtTime(f, t0);
    o.frequency.linearRampToValueAtTime(endF, t0 + d);
    lfo.frequency.value = rate;
    amount.gain.value = depth;
    lfo.connect(amount);
    amount.connect(o.frequency);
    g.gain.setValueAtTime(0.0001, t0);
    g.gain.exponentialRampToValueAtTime(vol, t0 + 0.07);
    g.gain.setValueAtTime(vol, t0 + d * 0.75);
    g.gain.exponentialRampToValueAtTime(0.0001, t0 + d);
    o.connect(g);
    g.connect(bus);
    for (const x of [o, lfo]) { x.start(t0); x.stop(t0 + d + 0.03); }
  };
  const noise = (d, freq, vol = 0.06, q = 1, sweep = null, delay = 0) => {
    const c = on();
    if (!c) return;
    const t0 = c.currentTime + delay;
    const buf = c.createBuffer(1, Math.max(1, Math.floor(c.sampleRate * d)), c.sampleRate);
    const data = buf.getChannelData(0);
    for (let i = 0; i < data.length; i += 1) data[i] = Math.random() * 2 - 1;
    const src = c.createBufferSource();
    src.buffer = buf;
    const f = c.createBiquadFilter();
    f.type = 'bandpass';
    f.frequency.setValueAtTime(freq, t0);
    f.Q.value = q;
    if (sweep) f.frequency.exponentialRampToValueAtTime(sweep, t0 + d);
    const g = c.createGain();
    g.gain.setValueAtTime(vol, t0);
    g.gain.exponentialRampToValueAtTime(0.0001, t0 + d);
    src.connect(f);
    f.connect(g);
    g.connect(bus);
    src.start(t0);
    src.stop(t0 + d + 0.02);
    return { src, g, f };
  };
  // Krar string: a burst of noise circulating in a delay line (Karplus-Strong).
  const strings = new Map();
  const krar = (f, delay = 0, vol = 0.22) => {
    const c = on();
    if (!c) return;
    let buf = strings.get(f);
    if (!buf) {
      buf = c.createBuffer(1, Math.floor(c.sampleRate * 0.9), c.sampleRate);
      const d = buf.getChannelData(0);
      const n = Math.round(c.sampleRate / f);
      for (let i = 0; i < n; i += 1) d[i] = Math.random() * 2 - 1;
      for (let i = n; i < d.length; i += 1) d[i] = (d[i - n] + d[i - n + 1]) * 0.497;
      strings.set(f, buf);
    }
    const src = c.createBufferSource();
    src.buffer = buf;
    const g = c.createGain();
    g.gain.value = vol;
    src.connect(g);
    g.connect(bus);
    src.start(c.currentTime + delay);
  };
  // Kebero: the low "dum" of the wide head and the dry "tak" of the narrow one.
  const dum = (delay = 0, vol = 0.22) => {
    tone(130, 0.32, 'sine', vol, 62, delay);
    noise(0.04, 300, vol * 0.3, 0.8, null, delay);
  };
  const tak = (delay = 0, vol = 0.1) => {
    tone(330, 0.07, 'triangle', vol, 200, delay);
    noise(0.05, 1700, vol, 1.2, null, delay);
  };
  const clap = (delay = 0, vol = 0.12) => {
    for (const k of [0, 0.011, 0.023]) noise(0.035, 1300 + k * 9000, vol, 0.9, null, delay + k);
  };
  // Breathy flute note with vibrato.
  const washint = (f, d, delay = 0, vol = 0.07) => {
    voice(f, d, delay, vol, 5.5, f * 0.012);
    noise(d, f * 2, vol * 0.18, 6, null, delay);
  };
  // እልልታ: a high voice flicked rapidly by the tongue.
  const ililta = (delay = 0) => {
    voice(1050, 0.9, delay, 0.06, 13, 190, 1350);
    voice(1062, 0.9, delay + 0.02, 0.035, 13, 180, 1365);
  };

  // Quiet background krar: a lilting tizita tune in 6/8 over a soft kebero. Numbers index TIZITA,
  // null is a rest; the phrases answer each other so the loop takes longer to tire of.
  const TUNE = [
    5, null, 4, 3, null, 2, 3, null, 4, 5, null, null,
    7, null, 6, 5, null, 4, 3, null, 2, 3, null, null,
    2, null, 3, 4, null, 5, 4, null, 3, 2, null, 1,
    0, null, 2, 3, null, 2, 0, null, null, null, null, null,
  ];
  const STEP = 0.23;
  let timer = 0;
  let beat = 0;
  let next = 0;
  // Notes are booked half a second ahead so a busy frame cannot make the tune stumble.
  const play = () => {
    if (document.hidden) return;
    const c = on();
    if (!c) return;
    if (next < c.currentTime) next = c.currentTime + 0.05;
    while (next < c.currentTime + 0.5) {
      const at = next - c.currentTime;
      const n = TUNE[beat % TUNE.length];
      if (n !== null) krar(TIZITA[n], at, 0.06);
      if (beat % 6 === 0) {
        dum(at, 0.035);
        krar(TIZITA[0] / 2, at, 0.05);
      } else if (beat % 6 === 4) tak(at, 0.012);
      beat += 1;
      next += STEP;
    }
  };

  const api = {
    music(playing) {
      clearInterval(timer);
      timer = playing ? setInterval(play, 200) : 0;
      if (playing) beat = 0;
    },
    get muted() { return muted; },
    toggle() {
      muted = !muted;
      try { localStorage.setItem('agar_mute', muted ? '1' : '0'); } catch (_) {}
      if (!muted) api.tap();
      return muted;
    },
    tap: () => krar(TIZITA[5], 0, 0.12),
    click: () => { krar(TIZITA[7], 0, 0.14); tak(0, 0.04); },
    place: () => { dum(0, 0.12); krar(TIZITA[3], 0.02, 0.14); },
    good: () => { krar(TIZITA[5]); krar(TIZITA[7], 0.09); krar(TIZITA[8], 0.18); clap(0.18, 0.07); },
    bad: () => { dum(0, 0.2); krar(MINOR[2] / 2, 0.05, 0.25); krar(MINOR[0] / 2, 0.22, 0.25); },
    // A kebero-and-clap groove, a rising krar run, then እልልታ.
    win: () => {
      [0, 0.45, 0.9].forEach((t) => { dum(t); tak(t + 0.22); tak(t + 0.34, 0.07); clap(t + 0.22); });
      [5, 6, 7, 8, 9, 8, 9].forEach((n, i) => krar(TIZITA[n], i * 0.13));
      ililta(0.55);
    },
    lose: () => { [4, 3, 2, 0].forEach((n, i) => washint(MINOR[n], 0.42, i * 0.34)); dum(1.36, 0.16); },
    // House
    brick: () => { tak(0, 0.12); noise(0.08, 900, 0.04); },
    hammer: () => { dum(0, 0.18); tak(0, 0.07); },
    dig: () => noise(0.2, 480, 0.08, 0.7, 240),
    // Coffee
    wash: () => noise(0.3, 1400, 0.07, 0.6, 700),
    // Beans crackling on the iron pan.
    roast: () => {
      noise(0.22, 2400, 0.02, 0.7);
      for (let i = 0; i < 4; i += 1) noise(0.012, 1800 + Math.random() * 2600, 0.11, 3, null, Math.random() * 0.2);
    },
    // Zenezena in the mukecha: a wooden knock, the beans crushing, the iron-like ring.
    pound: () => { tone(105, 0.16, 'sine', 0.22, 55); tone(410, 0.05, 'triangle', 0.09, 300); noise(0.09, 1900, 0.06, 0.8, 700); },
    // Coffee falling into a sini.
    pour: () => { noise(0.35, 900, 0.05, 2, 1600); for (let i = 0; i < 6; i += 1) tone(500 + i * 90, 0.04, 'sine', 0.025, 700 + i * 90, i * 0.055); },
    // The sini touching the rekebot, then a soft krar.
    chime: () => { tone(2350, 0.18, 'sine', 0.04); tone(3520, 0.12, 'sine', 0.02); krar(TIZITA[7], 0.05, 0.14); },
    // Held sounds: fire under the pan, water boiling, coffee pouring.
    loop(kind) {
      const c = on();
      if (!c) return { stop() {}, set() {} };
      const n = noise(60, kind === 'pour' ? 700 : kind === 'boil' ? 300 : 1100, 0.0001, kind === 'pour' ? 1.6 : 0.8);
      if (!n) return { stop() {}, set() {} };
      let stopped = false;
      return {
        set(v) {
          if (stopped) return;
          n.g.gain.setTargetAtTime(Math.max(0.0001, v * 0.075), c.currentTime, 0.08);
          n.f.frequency.setTargetAtTime((kind === 'boil' ? 260 : 620) + v * 700, c.currentTime, 0.12);
        },
        stop() {
          if (stopped) return;
          stopped = true;
          n.g.gain.setTargetAtTime(0.0001, c.currentTime, 0.05);
          setTimeout(() => n.src.stop(), 300);
        },
      };
    },
  };
  return api;
}
