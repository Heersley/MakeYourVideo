const fs = require('node:fs/promises');
const path = require('node:path');
const {withPipePool, evaluate, seek, capture} = require('./render_episode.cjs');

function measure() {
  const bounds = node => {
    const {left, top, right, bottom} = node.getBoundingClientRect();
    return [Math.floor(left), Math.floor(top), Math.ceil(right), Math.ceil(bottom)];
  };
  const effOpacity = node => {
    let op = 1;
    for (let item = node; item && item.nodeType === 1; item = item.parentElement) {
      const css = getComputedStyle(item);
      if (css.display === 'none' || css.visibility === 'hidden') return 0;
      op *= Number(css.opacity);
      if (op <= 0) return 0;
    }
    return op;
  };
  const isIgnored = node => {
    for (let item = node; item && item.nodeType === 1; item = item.parentElement) {
      if (item.getAttribute('aria-hidden') === 'true') return true;
      if (item.getAttribute('data-vibe-audit') === 'ignore') return true;
    }
    return false;
  };
  const boxes = [...document.querySelectorAll('[data-vibe-static-text]:not([data-holding="false"])')]
    .map(node => {
      const chain = [];
      for (let item = node; item; item = item.parentElement) chain.push(getComputedStyle(item));
      return {box: bounds(node), opacity: chain.reduce((v, css) => v * Number(css.opacity), 1),
        stationary: chain.every(css => css.transform === 'none' && css.filter === 'none')};
    });
  const faces = [...document.fonts].map(face => ({
    family: face.family.replace(/^["']|["']$/g, ''), weight: face.weight, status: face.status
  }));
  const details = [...document.querySelectorAll('[data-vibe-evidence]')].map(node => ({
    data: {...node.dataset}, box: bounds(node), text: node.textContent
  }));

  // Stage / slot layout audit: catches clipped equations/titles (including
  // whiteSpace:nowrap overflowing fixed-width StageLabel containers), sibling
  // text overlaps, and undersized readout/stage labels at preview time.
  const slots = {};
  for (const name of ['headline', 'stage', 'readout']) {
    const el = document.querySelector(`[data-vibe-slot="${name}"]`);
    if (el) slots[name] = bounds(el);
  }
  const slotElements = [...document.querySelectorAll('[data-vibe-slot]')];
  const auditItems = [];
  const clipping = [];
  const overlaps = [];
  const smallText = [];
  const seenGroupId = new WeakMap();
  let nextGroupId = 1;

  const groupIdFor = (el, slotEl) => {
    let cur = el;
    while (cur && cur !== slotEl && cur.parentElement && cur.parentElement !== slotEl) {
      const css = getComputedStyle(cur);
      if (css.position === 'absolute' || css.position === 'fixed') break;
      cur = cur.parentElement;
    }
    if (!cur) cur = el;
    if (!seenGroupId.has(cur)) seenGroupId.set(cur, nextGroupId++);
    return seenGroupId.get(cur);
  };

  const clipAncestors = (el, slotEl) => {
    const clips = [];
    for (let cur = el.parentElement; cur && cur.nodeType === 1; cur = cur.parentElement) {
      const css = getComputedStyle(cur);
      const ovX = css.overflowX || css.overflow;
      const ovY = css.overflowY || css.overflow;
      const isSvg = cur.tagName && cur.tagName.toLowerCase() === 'svg';
      if (ovX === 'hidden' || ovX === 'clip' || ovY === 'hidden' || ovY === 'clip' ||
          (isSvg && css.overflow !== 'visible')) {
        const r = cur.getBoundingClientRect();
        if (r.width > 0 && r.height > 0) {
          clips.push({box: [Math.floor(r.left), Math.floor(r.top), Math.ceil(r.right), Math.ceil(r.bottom)],
            xClip: ovX === 'hidden' || ovX === 'clip' || isSvg,
            yClip: ovY === 'hidden' || ovY === 'clip' || isSvg,
            slot: cur.getAttribute('data-vibe-slot') || cur.tagName.toLowerCase()});
        }
      }
      if (cur === slotEl) break;
    }
    return clips;
  };

  const checkClip = (item, el, slotEl) => {
    const [l, t, r, b] = item.box;
    for (const clip of clipAncestors(el, slotEl)) {
      const [cl, ct, cr, cb] = clip.box;
      const overL = clip.xClip ? Math.max(0, cl - l) : 0;
      const overR = clip.xClip ? Math.max(0, r - cr) : 0;
      const overT = clip.yClip ? Math.max(0, ct - t) : 0;
      const overB = clip.yClip ? Math.max(0, b - cb) : 0;
      if (Math.max(overL, overR, overT, overB) > 3) {
        clipping.push({
          slot: item.slot, kind: item.kind, text: item.text, box: item.box,
          clipContainer: clip.slot, clipBox: clip.box,
          overflowPx: {left: overL, top: overT, right: overR, bottom: overB}
        });
        break;
      }
    }
  };

  for (const slotEl of slotElements) {
    const slotName = slotEl.getAttribute('data-vibe-slot');
    const slotItems = [];

    // 1) Top-level <math> elements (measured as unified equation blocks, plus
    //    union of descendant glyph boxes to detect inner overflow).
    for (const mathEl of slotEl.querySelectorAll('math')) {
      if (mathEl.parentElement && mathEl.parentElement.closest('math')) continue;
      if (isIgnored(mathEl)) continue;
      const op = effOpacity(mathEl);
      if (op < 0.25) continue;
      let rect = mathEl.getBoundingClientRect();
      let l = rect.left, t = rect.top, r = rect.right, b = rect.bottom;
      for (const child of mathEl.querySelectorAll('mi, mn, mo, mtext, mfrac, msub, msup')) {
        const cr = child.getBoundingClientRect();
        if (cr.width > 0 && cr.height > 0) {
          l = Math.min(l, cr.left); t = Math.min(t, cr.top);
          r = Math.max(r, cr.right); b = Math.max(b, cr.bottom);
        }
      }
      if (r - l < 2 || b - t < 2) continue;
      const box = [Math.floor(l), Math.floor(t), Math.ceil(r), Math.ceil(b)];
      const fontSize = parseFloat(getComputedStyle(mathEl).fontSize) || 0;
      const text = (mathEl.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 60);
      const item = {slot: slotName, kind: 'math', text, box, fontSize: Math.round(fontSize * 10) / 10,
        opacity: Math.round(op * 100) / 100, groupId: groupIdFor(mathEl, slotEl), el: mathEl};
      checkClip(item, mathEl, slotEl);
      slotItems.push(item);
    }

    // 2) SVG <text> elements inside the slot.
    for (const svgText of slotEl.querySelectorAll('svg text')) {
      if (isIgnored(svgText)) continue;
      const op = effOpacity(svgText);
      if (op < 0.25) continue;
      const text = (svgText.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 60);
      if (!text) continue;
      const box = bounds(svgText);
      if (box[2] - box[0] < 2 || box[3] - box[1] < 2) continue;
      const fontSize = parseFloat(getComputedStyle(svgText).fontSize) || 0;
      const item = {slot: slotName, kind: 'svg-text', text, box, fontSize: Math.round(fontSize * 10) / 10,
        opacity: Math.round(op * 100) / 100, groupId: groupIdFor(svgText, slotEl), el: svgText};
      checkClip(item, svgText, slotEl);
      slotItems.push(item);
    }

    // 3) HTML text nodes via Range.getBoundingClientRect() (catches nowrap
    //    overflows even when the parent div has a fixed CSS width).
    const walker = document.createTreeWalker(slotEl, NodeFilter.SHOW_TEXT);
    const byGroup = new Map();
    for (let tn = walker.nextNode(); tn; tn = walker.nextNode()) {
      const raw = (tn.nodeValue || '').trim();
      if (!raw) continue;
      const el = tn.parentElement;
      if (!el || isIgnored(el)) continue;
      if (el.closest('math') || el.closest('svg')) continue;
      if (el.closest('[data-vibe-static-text]')) continue;
      const op = effOpacity(el);
      if (op < 0.25) continue;
      const range = document.createRange();
      range.selectNodeContents(tn);
      const rr = range.getBoundingClientRect();
      if (rr.width < 1 || rr.height < 1) continue;
      const box = [Math.floor(rr.left), Math.floor(rr.top), Math.ceil(rr.right), Math.ceil(rr.bottom)];
      const css = getComputedStyle(el);
      const fontSize = parseFloat(css.fontSize) || 0;
      const isSubSup = el.tagName === 'SUB' || el.tagName === 'SUP' ||
        (css.position === 'relative' && el.parentElement &&
         fontSize < (parseFloat(getComputedStyle(el.parentElement).fontSize) || 999) * 0.8);
      const gid = groupIdFor(el, slotEl);
      if (!byGroup.has(gid)) {
        byGroup.set(gid, {slot: slotName, kind: 'text', text: raw, box: [...box],
          fontSize: isSubSup ? 0 : fontSize, maxFontSize: fontSize,
          opacity: Math.round(op * 100) / 100, groupId: gid, el});
      } else {
        const g = byGroup.get(gid);
        g.box[0] = Math.min(g.box[0], box[0]);
        g.box[1] = Math.min(g.box[1], box[1]);
        g.box[2] = Math.max(g.box[2], box[2]);
        g.box[3] = Math.max(g.box[3], box[3]);
        g.text = (g.text + ' ' + raw).slice(0, 60);
        if (!isSubSup && fontSize > g.fontSize) g.fontSize = fontSize;
        if (fontSize > g.maxFontSize) g.maxFontSize = fontSize;
      }
    }
    for (const g of byGroup.values()) {
      g.fontSize = Math.round((g.fontSize || g.maxFontSize) * 10) / 10;
      checkClip(g, g.el, slotEl);
      slotItems.push(g);
    }

    // Also check headline [data-vibe-static-text] against headline slot clip
    if (slotName === 'headline') {
      for (const st of slotEl.querySelectorAll('[data-vibe-static-text]:not([data-holding="false"])')) {
        if (isIgnored(st)) continue;
        const op = effOpacity(st);
        if (op < 0.25) continue;
        const box = bounds(st);
        const text = (st.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 60);
        checkClip({slot: slotName, kind: 'headline', text, box}, st, slotEl);
      }
    }

    // 4) Pairwise overlap detection between distinct groups inside the same slot
    for (let i = 0; i < slotItems.length; i++) {
      const a = slotItems[i];
      if (a.opacity < 0.35) continue;
      if (slotName === 'readout' && a.fontSize > 0 && a.fontSize < 40) {
        smallText.push({slot: slotName, kind: a.kind, text: a.text, fontSize: a.fontSize, floor: 40, box: a.box});
      } else if (slotName === 'stage' && a.kind !== 'math' && a.fontSize > 0 && a.fontSize < 32) {
        smallText.push({slot: slotName, kind: a.kind, text: a.text, fontSize: a.fontSize, floor: 32, box: a.box});
      }
      for (let j = i + 1; j < slotItems.length; j++) {
        const b = slotItems[j];
        if (b.opacity < 0.35) continue;
        if (a.groupId === b.groupId) continue;
        if (a.el && b.el && (a.el.contains(b.el) || b.el.contains(a.el))) continue;
        const ovW = Math.min(a.box[2], b.box[2]) - Math.max(a.box[0], b.box[0]);
        const ovH = Math.min(a.box[3], b.box[3]) - Math.max(a.box[1], b.box[1]);
        const minH = Math.min(a.box[3] - a.box[1], b.box[3] - b.box[1]);
        // Require >= 25% of the smaller box's height (at least 14px) so intentional
        // tight line-stacking (8-10px CSS empty descender brush) never false-flags.
        if (ovW > 8 && ovH > Math.max(14, Math.round(minH * 0.25))) {
          overlaps.push({
            slot: slotName,
            a: {kind: a.kind, text: a.text, box: a.box},
            b: {kind: b.kind, text: b.text, box: b.box},
            overlapPx: [ovW, ovH]
          });
        }
      }
      auditItems.push({slot: a.slot, kind: a.kind, text: a.text, box: a.box, fontSize: a.fontSize});
    }
  }

  return {boxes, faces, details, audit: {slots, items: auditItems, clipping, overlaps, smallText}};
}

function buildFrameChunks(frames, maxWorkers) {
  // Keep adjacent frames (e.g. non-hard-cut seam pairs [a, a+1]) together on
  // the same browser worker in ascending order so Chromium's Skia dirty-rect
  // rasterization never introduces cross-process AA drift across a seam pair.
  const runs = [];
  for (const frame of frames) {
    const prev = runs.at(-1);
    if (prev && frame - prev.at(-1) <= 1) prev.push(frame);
    else runs.push([frame]);
  }
  const count = Math.max(1, Math.min(maxWorkers, runs.length));
  const chunks = Array.from({length: count}, () => []);
  const target = Math.ceil(frames.length / count);
  let ci = 0;
  for (const run of runs) {
    if (ci < count - 1 && chunks[ci].length > 0 && chunks[ci].length + run.length > target) {
      ci++;
    }
    chunks[ci].push(...run);
  }
  return chunks.filter(chunk => chunk.length > 0);
}

async function main() {
  const config = path.resolve(process.argv[2]);
  const work = path.dirname(config);
  const {plan, frames, pngFrames} = JSON.parse(await fs.readFile(config, 'utf8'));
  const png = new Set(pngFrames);
  const maxWorkers = Math.max(1, Math.min(plan.concurrency || 4, frames.length, 6));
  const chunks = buildFrameChunks(frames, maxWorkers);
  await withPipePool({...plan, work}, chunks.length, async pool => {
    const {product} = await pool[0].cdp.send('Browser.getVersion');
    const measurements = {};
    const measureExpr = '(' + measure.toString() + ')()';
    await Promise.all(pool.map(async (worker, workerIdx) => {
      for (const frame of chunks[workerIdx]) {
        if (!Number.isInteger(frame) || frame < 0 || frame >= plan.frames) {
          throw Error('Evidence frame out of bounds: ' + frame);
        }
        await seek(worker.cdp, worker.sessionId, frame, plan.composition);
        measurements[frame] = await evaluate(worker.cdp, worker.sessionId, measureExpr);
        if (png.has(frame)) {
          await fs.writeFile(path.join(work, 'frame-' + frame + '.png'),
            await capture(worker.cdp, worker.sessionId));
        }
      }
    }));
    await fs.writeFile(path.join(work, 'dom.json'), JSON.stringify({browser: product, frames: measurements}));
  });
}

if (require.main === module) main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
