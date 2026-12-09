export const pixelBull = [
  "................",
  "................",
  "..X..........G..",
  "..XX........XX..",
  "...XX......XX...",
  "....XXXXXXXX....",
  "....XXXXXXXX....",
  "....XX.XX.XX....",
  "....XXXXXXXX....",
  "....XXXXXXXX....",
  "...XXXXXXXXXX...",
  "...XXX.XX.XXX...",
  "...XXXXXXXXXX...",
  "....XXXXXXXX....",
  "................",
  "................",
] as const;

export const PIXEL_BULL_COLS = pixelBull[0].length;
export const PIXEL_BULL_ROWS = pixelBull.length;

const GOLD = "#FFC53D";
const GREEN = "#2BD97C";
const NAVY = "#060A1A";

export function pixelBullRects(cell = 1, ox = 0, oy = 0) {
  const rects: { x: number; y: number; w: number; fill: string }[] = [];
  pixelBull.forEach((row, r) =>
    [...row].forEach((ch, c) => {
      if (ch === "X" || ch === "G") rects.push({ x: ox + c * cell, y: oy + r * cell, w: cell, fill: ch === "G" ? GREEN : GOLD });
    }),
  );
  return rects;
}

export function pixelBullSvgBody(cell: number, ox = 0, oy = 0) {
  const rects = pixelBullRects(cell, ox, oy)
    .map((r) => `<rect x="${r.x}" y="${r.y}" width="${r.w}" height="${r.w}" fill="${r.fill}"/>`)
    .join("");
  return `<g shape-rendering="crispEdges">${rects}</g>`;
}

export function markSvg(size = 64, tile = true) {
  const bg = tile ? `<rect width="16" height="16" rx="3.5" fill="${NAVY}"/>` : "";
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="0 0 16 16">${bg}${pixelBullSvgBody(1)}</svg>`;
}
