export const pixelBull = [
  "X.............X",
  "X.............X",
  "XX...........XX",
  ".XXXXXXXXXXXXX.",
  "..XXXXXXXXXXX..",
  "XX.XX.XXX.XX.XX",
  "...XXXXXXXXX...",
  "....XXXXXXX....",
  "...XXXXXXXXX...",
  "...XXXXXXXXX...",
  "...XX.XGX.XX...",
  "....XXXXXXX....",
] as const;

export const PIXEL_BULL_CELL = 2.6;
export const PIXEL_BULL_COLS = pixelBull[0].length;
export const PIXEL_BULL_ROWS = pixelBull.length;

const GOLD = "#FFC53D";
const GREEN = "#2BD97C";

export function pixelBullRects(cell: number, ox = 0, oy = 0) {
  const rects: { x: number; y: number; w: number; fill: string }[] = [];
  pixelBull.forEach((row, r) =>
    [...row].forEach((ch, c) => {
      if (ch === "X" || ch === "G") rects.push({ x: ox + c * cell, y: oy + r * cell, w: cell, fill: ch === "G" ? GREEN : GOLD });
    }),
  );
  return rects;
}

export function pixelBullSvgBody(cell: number, ox = 0, oy = 0) {
  return `<g shape-rendering="crispEdges">` + pixelBullRects(cell, ox, oy)
    .map((r) => `<rect x="${r.x}" y="${r.y}" width="${r.w + 0.06}" height="${r.w + 0.06}" fill="${r.fill}"/>`)
    .join("") + "</g>";
}

export function markSvg(size = 64, tile = true) {
  const cell = PIXEL_BULL_CELL;
  const ox = (52 - PIXEL_BULL_COLS * cell) / 2;
  const oy = (52 - PIXEL_BULL_ROWS * cell) / 2;
  const bg = tile ? `<rect x="1" y="1" width="50" height="50" rx="14" fill="#060A1A" stroke="#FFC53D" stroke-opacity="0.35" stroke-width="1"/>` : "";
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="0 0 52 52" shape-rendering="crispEdges">${bg}${pixelBullSvgBody(cell, ox, oy)}</svg>`;
}
