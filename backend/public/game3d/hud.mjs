// Everything drawn on top of the 3D picture: buttons, trays, hearts, speech bubbles.
import { COMMON } from './guides.mjs';

const el = (tag, cls, html) => {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (html !== undefined) n.innerHTML = html;
  if (tag === 'button') n.type = 'button';
  return n;
};

export function createHud(root, { onExit, onLayout, onPause }) {
  root.innerHTML = '';
  const canvas = el('canvas', 'g3-canvas');
  const fade = el('div', 'g3-fade');
  const bubbles = el('div', 'g3-bubbles');
  const top = el('div', 'g3-top');
  const exit = el('button', 'g3-round g3-glass', '✕');
  exit.setAttribute('aria-label', 'ውጣ');
  exit.onclick = () => onExit();
  const title = el('div', 'g3-title g3-glass', '<span class="ic"></span><div class="txt"><b></b><small></small></div><span class="g3-badge"></span>');
  const hearts = el('div', 'g3-hearts g3-glass');
  const help = el('button', 'g3-round g3-glass', '❓');
  help.setAttribute('aria-label', 'መመሪያ');
  help.hidden = true;
  top.append(exit, title, hearts, help);
  const modal = el('div', 'g3-modal');
  modal.hidden = true;
  let guide = null; // the pop-up of the step being played, for ❓
  const timer = el('div', 'g3-timer', '<i></i>');
  const views = el('div', 'g3-views');
  const say = el('div', 'g3-say g3-glass');
  say.setAttribute('role', 'status');
  const bottom = el('div', 'g3-bottom');
  const slot = { clues: el('div'), panel: el('div'), actions: el('div'), tray: el('div'), card: el('div') };
  bottom.append(slot.clues, slot.panel, slot.actions, slot.tray, slot.card);
  const result = el('div', 'g3-result g3-glass');
  result.hidden = true;
  const load = el('div', 'g3-load');
  load.hidden = true;
  root.append(canvas, fade, bubbles, timer, views, say, bottom, modal, top, result, load);

  const measure = () => onLayout(70, result.hidden ? bottom.offsetHeight : result.offsetHeight + 14);
  if (window.ResizeObserver) new ResizeObserver(measure).observe(bottom);
  let sayTimer = 0;

  const popup = ({ icon, title: head, how, button }, done) => {
    const box = el('div', 'g3-guide g3-glass');
    const list = el('ol');
    how.forEach((t) => list.append(el('li', '', t)));
    const b = el('button', 'g3-go', button);
    b.onclick = () => {
      modal.hidden = true;
      done();
    };
    box.append(el('div', 'big', icon), el('h3', '', head), list, el('small', '', COMMON), b);
    modal.innerHTML = '';
    modal.append(box);
    modal.hidden = false;
  };
  help.onclick = () => {
    if (!guide || !modal.hidden) return;
    onPause?.(true); // timers must not run while the player reads
    popup({ ...guide, button: '▶ ቀጥል' }, () => onPause?.(false));
  };

  const hud = {
    canvas,
    loading(icon, text, retry) {
      load.hidden = !icon;
      load.innerHTML = '';
      if (!icon) return;
      load.append(el('div', 'ic', icon), el('div', '', text));
      if (retry) {
        const b = el('button', 'g3-go', '🔁 እንደገና ሞክር');
        b.onclick = retry;
        const out = el('button', 'g3-go plain', 'ውጣ');
        out.onclick = () => onExit();
        load.append(b, out);
      }
    },
    title(icon, text, small = '') {
      title.querySelector('.ic').textContent = icon;
      title.querySelector('b').textContent = text;
      title.querySelector('small').textContent = small;
      hud.badge('');
    },
    badge(text) {
      title.querySelector('.g3-badge').textContent = text;
    },
    hearts(n, max = 3) {
      hearts.hidden = max === 0;
      hearts.style.display = max === 0 ? 'none' : '';
      hearts.innerHTML = Array.from({ length: max }, (_, i) => `<i class="${i < n ? '' : 'off'}">❤️</i>`).join('');
      hearts.setAttribute('aria-label', `${n}/${max}`);
    },
    time(k) {
      timer.classList.toggle('on', k !== null);
      timer.classList.toggle('low', k !== null && k < 0.25);
      if (k !== null) timer.firstChild.style.transform = `scaleX(${k})`;
    },
    say(text, kind = '', ms = 1500) {
      say.textContent = text;
      say.className = `g3-say g3-glass on ${kind}`;
      clearTimeout(sayTimer);
      sayTimer = setTimeout(() => say.classList.remove('on'), ms);
    },
    // Instruction card; resolves when the player presses the button.
    // With `how` it is a step's guide: a pop-up in the middle of the screen.
    card({ icon, title: head, text, how, button = '▶ ጀምር' }) {
      return new Promise((done) => {
        if (how) {
          guide = { icon, title: head, how };
          help.hidden = false;
          popup({ ...guide, button }, done);
          return;
        }
        const c = el('div', 'g3-card g3-glass');
        c.append(el('div', 'big', icon), el('h3', '', head), el('p', '', text));
        const b = el('button', 'g3-go', button);
        b.onclick = () => {
          slot.card.innerHTML = '';
          done();
        };
        c.append(b);
        slot.card.innerHTML = '';
        slot.card.append(c);
      });
    },
    // items: [{ key, name, img | emoji }]. onPick(key), onDrag(key, x, y, phase)
    tray(items, { onPick, onDrag } = {}) {
      slot.tray.innerHTML = '';
      if (!items || !items.length) return;
      const box = el('div', 'g3-tray g3-glass');
      for (const it of items) {
        const b = el('button', '', it.img ? `<img alt="" src="${it.img}">` : `<span class="em">${it.emoji}</span>`);
        b.append(el('span', 'nm', it.name));
        b.dataset.key = it.key;
        b.onclick = () => onPick(it.key);
        if (onDrag) {
          // Pull an item up out of the tray to drop it straight into the room.
          let from = null;
          b.addEventListener('pointerdown', (e) => { from = { x: e.clientX, y: e.clientY, on: false }; });
          b.addEventListener('pointermove', (e) => {
            if (!from) return;
            if (!from.on && from.y - e.clientY > 14 && Math.abs(e.clientX - from.x) < from.y - e.clientY + 20) {
              from.on = true;
              b.setPointerCapture(e.pointerId);
              onPick(it.key);
            }
            if (from.on) onDrag(it.key, e.clientX, e.clientY);
          });
          const stop = () => { from = null; };
          b.addEventListener('pointerup', stop);
          b.addEventListener('pointercancel', stop);
        }
        box.append(b);
      }
      slot.tray.append(box);
    },
    trayPick(key) {
      slot.tray.querySelectorAll('button').forEach((b) => b.classList.toggle('on', b.dataset.key === key));
    },
    actions(list) {
      slot.actions.innerHTML = '';
      if (!list || !list.length) return;
      const box = el('div', 'g3-actions');
      for (const a of list) {
        const b = el('button', a.main ? 'main' : 'g3-glass', a.label);
        b.disabled = Boolean(a.off);
        if (a.aria) b.setAttribute('aria-label', a.aria);
        b.onclick = a.on;
        box.append(b);
      }
      slot.actions.append(box);
    },
    clues(lines) {
      slot.clues.innerHTML = '';
      if (!lines) return null;
      const ul = el('ul', 'g3-clues g3-glass');
      lines.forEach((t) => ul.append(el('li', '', t)));
      slot.clues.append(ul);
      return (states) => [...ul.children].forEach((li, i) => { li.className = states[i] === null ? '' : states[i] ? 'ok' : 'no'; });
    },
    pads(list, onTap) {
      slot.panel.innerHTML = '';
      if (!list) return null;
      const box = el('div', 'g3-pads');
      const btns = list.map((p, i) => {
        const b = el('button', 'g3-glass', `<b>${p.icon}</b>${p.name}`);
        b.addEventListener('pointerdown', (e) => {
          e.preventDefault();
          onTap(i);
        });
        b.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') onTap(i); });
        box.append(b);
        return b;
      });
      slot.panel.append(box);
      return (i, ms = 200) => {
        btns[i].classList.add('lit');
        setTimeout(() => btns[i].classList.remove('lit'), ms);
      };
    },
    // Order panel for one guest. Rows toggle, the pour button is press-and-hold.
    order(rows, { onDown, onUp }) {
      slot.panel.innerHTML = '';
      if (!rows) return null;
      const box = el('div', 'g3-order g3-glass');
      const value = {};
      for (const row of rows) {
        const line = el('div', 'row');
        value[row.key] = row.options[0].v;
        for (const o of row.options) {
          const b = el('button', o === row.options[0] ? 'on' : '', o.label);
          b.onclick = () => {
            value[row.key] = o.v;
            [...line.children].forEach((x) => x.classList.toggle('on', x === b));
          };
          line.append(b);
        }
        box.append(line);
      }
      const pour = el('button', 'g3-go pour', '🫖 ተጭነው ይያዙ — ይቅዱ');
      let down = false;
      pour.addEventListener('pointerdown', (e) => {
        e.preventDefault();
        pour.setPointerCapture?.(e.pointerId);
        down = true;
        pour.classList.add('now');
        onDown();
      });
      const up = () => {
        if (!down) return;
        down = false;
        pour.classList.remove('now');
        onUp(value);
      };
      pour.addEventListener('pointerup', up);
      pour.addEventListener('pointercancel', up);
      pour.addEventListener('contextmenu', (e) => e.preventDefault());
      box.append(pour);
      slot.panel.append(box);
      return value;
    },
    views(list, current) {
      views.innerHTML = '';
      for (const v of list || []) {
        const b = el('button', `g3-round g3-glass${v.key === current ? ' on' : ''}`, v.icon);
        b.setAttribute('aria-label', v.name);
        b.title = v.name;
        b.onclick = () => {
          if (!v.toggle) [...views.children].forEach((x) => x.classList.toggle('on', x === b));
          v.on();
        };
        views.append(b);
      }
    },
    bubble(html) {
      const b = el('div', 'g3-bubble', html);
      bubbles.append(b);
      return {
        at(p) {
          b.style.transform = `translate(${p.x}px, ${p.y}px) translate(-50%, -115%)`;
          b.style.visibility = p.behind ? 'hidden' : '';
        },
        remove: () => b.remove(),
      };
    },
    fade(on) {
      fade.classList.toggle('on', on);
      return new Promise((r) => setTimeout(r, 300));
    },
    result(view) {
      result.hidden = !view;
      result.innerHTML = '';
      if (!view) return null;
      hud.clear();
      if (view.stars !== undefined) result.append(el('div', 'stars', [1, 2, 3].map((i) => `<i class="${i <= view.stars ? 'on' : ''}">⭐</i>`).join('')));
      result.append(el('h2', '', view.title));
      if (view.text) result.append(el('p', '', view.text));
      const coin = el('div', 'coin');
      if (view.coin) result.append(coin);
      const btns = el('div', 'btns');
      for (const b of view.buttons) {
        const n = el('button', `g3-go${b.main ? ' wide' : ' plain'}`, b.label);
        n.onclick = b.on;
        btns.append(n);
      }
      result.append(btns);
      measure();
      return (text) => { coin.textContent = text; };
    },
    clear() {
      for (const s of Object.values(slot)) s.innerHTML = '';
      views.innerHTML = '';
      bubbles.innerHTML = '';
      guide = null;
      help.hidden = true;
      modal.hidden = true;
      onPause?.(false);
      hud.time(null);
      measure();
    },
  };
  return hud;
}
