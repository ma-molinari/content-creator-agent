"""Conservative browser geometry checks for rendered HTML slides."""

from __future__ import annotations

# Text node rectangles avoid treating nested spans and their parents as collisions.
VISUAL_LAYOUT_JS = r"""() => {
  const fragments = [];
  const context = document.createElement('canvas').getContext('2d');
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode, el = node.parentElement;
    if (!node.textContent.trim() || !el || ['SCRIPT', 'STYLE'].includes(el.tagName)) continue;
    const style = getComputedStyle(el);
    if (style.display === 'none' || style.visibility !== 'visible' || Number(style.opacity) === 0) continue;
    context.font = style.font;
    const metrics = context.measureText(node.textContent);
    const range = document.createRange(); range.selectNodeContents(node);
    for (const rect of range.getClientRects()) {
      if (rect.width < 2 || rect.height < 2) continue;
      let clipped = rect.left < -2 || rect.top < -2 || rect.right > innerWidth + 2 || rect.bottom > innerHeight + 2;
      for (let parent = el.parentElement; parent && parent !== document.body; parent = parent.parentElement) {
        const cs = getComputedStyle(parent), box = parent.getBoundingClientRect();
        if ((cs.overflowX === 'hidden' || cs.overflowX === 'clip') && (rect.left < box.left - 2 || rect.right > box.right + 2)) clipped = true;
        if ((cs.overflowY === 'hidden' || cs.overflowY === 'clip') && (rect.top < box.top - 2 || rect.bottom > box.bottom + 2)) clipped = true;
      }
      // Range rectangles include font ascent/descent that may extend into the
      // next line even when the visible glyphs do not touch.
      const fontHeight = metrics.fontBoundingBoxAscent + metrics.fontBoundingBoxDescent;
      let inkTop = rect.top, inkBottom = rect.bottom;
      if (fontHeight > 0 && metrics.actualBoundingBoxAscent + metrics.actualBoundingBoxDescent > 0) {
        const scale = rect.height / fontHeight;
        const baseline = rect.top + metrics.fontBoundingBoxAscent * scale;
        inkTop = Math.max(rect.top, baseline - metrics.actualBoundingBoxAscent * scale - 2);
        inkBottom = Math.min(rect.bottom, baseline + metrics.actualBoundingBoxDescent * scale + 2);
      }
      fragments.push({el, rect, clipped, inkTop, inkBottom});
      if (fragments.length >= 300) break;
    }
    if (fragments.length >= 300) break;
  }
  let collision = false;
  for (let i = 0; i < fragments.length && !collision; i++) for (let j = i + 1; j < fragments.length; j++) {
    const a = fragments[i], b = fragments[j];
    if (a.el === b.el || a.el.contains(b.el) || b.el.contains(a.el)) continue;
    const w = Math.min(a.rect.right,b.rect.right)-Math.max(a.rect.left,b.rect.left);
    const h = Math.min(a.inkBottom,b.inkBottom)-Math.max(a.inkTop,b.inkTop);
    const aArea = a.rect.width * (a.inkBottom - a.inkTop);
    const bArea = b.rect.width * (b.inkBottom - b.inkTop);
    if (w > 3 && h > 3 && w*h > Math.min(aArea,bArea)*0.1) { collision = true; break; }
  }
  // Only flag solid elements stacked above text; backgrounds and ancestors are intentional.
  let occluded = false;
  for (const {el, rect} of fragments) {
    let covered = 0;
    for (const x of [0.2, 0.5, 0.8]) for (const y of [0.3, 0.5, 0.7]) {
      const px = rect.left + rect.width*x, py = rect.top + rect.height*y;
      if (px < 0 || py < 0 || px >= innerWidth || py >= innerHeight) continue;
      const stack = document.elementsFromPoint(px, py);
      const textIndex = stack.findIndex(item => item === el || el.contains(item));
      if (textIndex < 0) continue;
      if (stack.slice(0, textIndex).some(item => {
        if (item.contains(el) || el.contains(item)) return false;
        const cs = getComputedStyle(item), color = cs.backgroundColor;
        const alpha = color.match(/rgba?\([^)]*[,/]\s*([\d.]+)\s*\)$/);
        return cs.visibility === 'visible' && Number(cs.opacity) >= 0.9 && color !== 'transparent' && color !== 'rgba(0, 0, 0, 0)' && (!color.startsWith('rgba') || (alpha && Number(alpha[1]) >= 0.9));
      })) covered++;
    }
    if (covered >= 3) { occluded = true; break; }
  }
  const cells = [...new Set(fragments.map(({rect}) => `${Math.round(rect.left/135)},${Math.round(rect.top/135)},${Math.round(rect.width/135)}`))].sort();
  return {collision: collision || occluded, clipped: fragments.some(f => f.clipped), cells};
}"""


def repeated_layouts(layouts: list[dict]) -> bool:
    """Detect near-identical text geometry in three consecutive slides."""
    for index in range(len(layouts) - 2):
        group = [set(item.get("cells") or []) for item in layouts[index:index + 3]]
        if any(len(cells) < 3 for cells in group):
            continue
        if all(len(a & b) / len(a | b) >= 0.85 for a, b in zip(group, group[1:])):
            return True
    return False
