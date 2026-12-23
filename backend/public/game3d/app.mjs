// Shell of the 3D games: the level map, running one level, saving progress and paying coins.
import { Engine } from './engine.mjs';
import { createHud } from './hud.mjs';
import { createSfx } from './sfx.mjs';
import { buildLevel, builtRooms, housePlan, cleanProgress, clampLevel, MAX_LEVEL, mergeProgress, openLevel, starsFor, STEPS, stepsOf, withResult } from './levels.mjs';
import { playHouse, previewHouse } from './house-game.mjs';
import { playCoffee, previewCoffee } from './coffee-game.mjs';

const MODELS = './game3d/assets/models.bin';
const key = (mode) => `agar3d_${mode}`;
const MODE = {
  coffee: { icon: '☕', name: 'የቡና ጥግ', unit: 'ሥነ ሥርዓት', play: playCoffee },
  house: { icon: '🏠', name: 'ቤት መሥራት', unit: 'ቤት', play: playHouse },
};

export function createGame3d({ root, api, tg, onClose, onCoins }) {
  const sfx = createSfx();
  const haptic = (kind = 'light') => {
    try { tg?.HapticFeedback?.impactOccurred(kind); } catch (_) {}
  };
  let engine = null;
  let hud = null;
  let mode = 'coffee';
  let busy = false;
  let round = null;
  let connected = false; // with a connection the coffee corner moves inside the house
  const progress = { coffee: '', house: '' };
  for (const m of ['coffee', 'house']) {
    try { progress[m] = cleanProgress(localStorage.getItem(key(m)) || ''); } catch (_) {}
  }

  const save = async (m) => {
    try { localStorage.setItem(key(m), progress[m]); } catch (_) {}
    const sent = await api?.saveProgress?.(m, progress[m]);
    if (sent) progress[m] = mergeProgress(progress[m], sent);
  };

  async function open(startMode, levels, opts) {
    if (opts) connected = Boolean(opts.connected);
    mode = startMode === 'house' ? 'house' : 'coffee';
    if (levels) for (const m of ['coffee', 'house']) progress[m] = mergeProgress(progress[m], levels[m] || '');
    root.hidden = false;
    document.body.style.overflow = 'hidden';
    if (!hud) {
      window.__agar3d = { get engine() { return engine; }, get hud() { return hud; } };
      hud = createHud(root, {
      onPause: (on) => { if (engine) engine.paused = on; }, onExit: close, onLayout: (t, b) => engine?.setInsets(t, b) });
      engine = new Engine(hud.canvas);
    }
    if (!await load()) return;
    engine.start();
    sfx.music(true);
    showMap();
  }

  async function load() {
    hud.loading('🏗️', 'በመጫን ላይ…');
    try {
      await engine.load(MODELS, mode === 'coffee');
    } catch (err) {
      hud.loading('📡', 'ጨዋታውን መጫን አልተቻለም። ኢንተርኔትዎን ይፈትሹ።', () => open(mode));
      return false;
    }
    hud.loading(null);
    return true;
  }

  function close() {
    engine?.stop();
    sfx.music(false);
    hud?.clear();
    hud?.result(null);
    root.hidden = true;
    document.body.style.overflow = '';
    onClose?.(progress);
  }

  // The salon furniture of the house the player has built, to stand in the coffee corner.
  function salonItems() {
    const at = openLevel(progress.house) - 1;
    const unit = Math.floor(at / STEPS) + 1;
    const of = (u, step) => (builtRooms(u, step)[housePlan(u).rooms.findIndex((r) => r.id === 'salon')] || []).map((p) => p.id);
    const now = of(unit, at % STEPS);
    return now.length || unit === 1 ? now : of(unit - 1, STEPS);
  }

  // ── Level map: the 100 houses / ceremonies, ten steps each ────────────────
  function showMap() {
    busy = false;
    engine.reset();
    engine.onTap = null;
    engine.onHold = null;
    engine.onFrame = null;
    hud.clear();
    hud.result(null);
    hud.hearts(0, 0);
    const open1 = openLevel(progress[mode]);
    const meta = MODE[mode];
    const unit = Math.floor((open1 - 1) / STEPS) + 1;
    const stars = [...progress[mode]].reduce((s, c) => s + Number(c), 0);
    hud.title(meta.icon, meta.name, `${meta.unit} ${Math.min(100, unit)}/100 · ⭐ ${stars}`);
    // A quiet view of the next level's world behind the menu.
    const peek = buildLevel(mode, open1);
    engine.setSky(peek.sky ?? peek.plan?.sky ?? 0);
    if (mode === 'coffee') Object.assign(peek, { home: salonItems(), indoors: connected });
    (mode === 'house' ? previewHouse : previewCoffee)(engine, peek);
    const steps = stepsOf(mode);
    const stepNow = (open1 - 1) % STEPS;
    hud.views([
      { key: 'other', icon: mode === 'coffee' ? '🏠' : '☕', name: MODE[mode === 'coffee' ? 'house' : 'coffee'].name, toggle: true, on: () => {
        mode = mode === 'coffee' ? 'house' : 'coffee';
        sfx.tap();
        load().then((ok) => ok && showMap());
      } },
      { key: 'sound', icon: sfx.muted ? '🔇' : '🔊', name: 'ድምፅ', toggle: true, on: () => {
        sfx.toggle();
        showMap();
      } },
    ], null);
    hud.tray(steps.map((s, i) => ({
      key: String(i),
      emoji: i < stepNow ? '✅' : i === stepNow ? s.icon : '🔒',
      name: s.am,
    })), { onPick: (i) => {
      const n = Number(i);
      if (n > stepNow) {
        hud.say('መጀመሪያ ያለፉትን ደረጃዎች ይጨርሱ', '', 1600);
        return;
      }
      play((unit - 1) * STEPS + n + 1);
    } });
    hud.card({
      icon: steps[stepNow].icon,
      title: `${meta.unit} ${unit} · ደረጃ ${open1}`,
      text: `${steps[stepNow].am} — ${MAX_LEVEL} ደረጃዎች ከ${MAX_LEVEL / STEPS} ${meta.unit}።${mode === 'coffee' && !connected ? ' ለአሁኑ ከቤት ውጪ በረንዳ ላይ ነዎት 😉 ግንኙነት ሲያገኙ ወደ ቤት ይገባሉ።' : ''}`,
      button: `▶ ደረጃ ${open1} ጀምር`,
    }).then(() => play(open1));
  }

  async function play(n) {
    if (busy) return;
    busy = true;
    const level = buildLevel(mode, clampLevel(n));
    if (mode === 'coffee') Object.assign(level, { home: salonItems(), indoors: connected });
    await hud.fade(true);
    engine.reset();
    hud.clear();
    hud.result(null);
    engine.onTap = null;
    engine.onHold = null;
    engine.onFrame = null;
    await hud.fade(false);
    // The server times the round, so a level can only pay out after it has really been played.
    round = await api?.startRound?.(`${mode}3d`);
    MODE[mode].play({
      engine, hud, level, sfx, haptic,
      finish: (r) => done(level, r),
    });
  }

  async function done(level, r) {
    busy = false;
    engine.onTap = null;
    engine.onHold = null;
    const stars = r.ok ? starsFor(r.mistakes || 0, r.hints || 0) : 0;
    const last = level.level >= MAX_LEVEL;
    const meta = MODE[mode];
    if (!r.ok) sfx.lose();
    if (r.ok) {
      progress[mode] = withResult(progress[mode], level.level, stars);
      save(mode);
    }
    const next = r.ok && !last ? level.level + 1 : level.level;
    const setCoin = hud.result({
      stars: r.ok ? stars : undefined,
      title: r.ok ? (last ? '👑 ሁሉንም ደረጃ ጨርሰዋል!' : `ደረጃ ${level.level} ተጠናቋል`) : 'እንደገና ይሞክሩ',
      text: r.ok
        ? `${meta.unit} ${level.house} · ${(level.step + 1)}/${STEPS}${level.step === STEPS - 1 ? ` · ${meta.unit} ተጠናቋል! 🎉` : ''}`
        : 'ልብዎ አልቋል። ደረጃው እንደገና ይጀምራል።',
      coin: r.ok,
      buttons: [
        ...(r.ok && !last ? [{ label: `▶ ደረጃ ${next}`, main: true, on: () => play(next) }] : []),
        ...(r.ok ? [] : [{ label: '🔁 እንደገና', main: true, on: () => play(level.level) }]),
        { label: '🗺️ ደረጃዎች', on: showMap },
        { label: '🏠 ውጣ', on: close },
      ],
    });
    if (r.ok && round && api?.earn) {
      const token = round;
      round = null;
      const got = await api.earn(token);
      if (got && got.earned > 0) {
        setCoin?.(`🪙 +${got.earned} ሳንቲም`);
        onCoins?.(got.wallet);
        haptic('medium');
      } else if (got && got.capReached) setCoin?.('🪙 የዛሬው ገደብ ደርሷል');
      else setCoin?.('');
    }
  }

  return { open, close, progress };
}

