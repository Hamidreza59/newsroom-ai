export const pixelBull = [
  "................",
  "..G..........E..",
  "..G..........G..",
  "..GG........GG..",
  "...GGG....GGG...",
  "...GGGGGGGGGG...",
  "...GGGGGGGGGG...",
  ".GGGG.GGGG.GGGG.",
  "...GGGGGGGGGG...",
  "....GGGGGGGG....",
  "....GGGGGGGG....",
  "...MMMMMMMMMM...",
  "...MM.MMMM.MM...",
  "...MMMMMMMMMM...",
  "....MMMMMMMM....",
  "................",
] as const;

export const PIXEL_BULL_COLS = pixelBull[0].length;
export const PIXEL_BULL_ROWS = pixelBull.length;

const GOLD = "#FFC53D";
const GREEN = "#2BD97C";
const MUZZLE = "#FFE08A";
const NAVY = "#060A1A";

export function pixelBullRects(cell = 1, ox = 0, oy = 0) {
  const rects: { x: number; y: number; w: number; fill: string }[] = [];
  pixelBull.forEach((row, r) =>
    [...row].forEach((ch, c) => {
      const fill = ({ G: GOLD, M: MUZZLE, E: GREEN } as Record<string, string>)[ch];
      if (fill) rects.push({ x: ox + c * cell, y: oy + r * cell, w: cell, fill });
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
  const bg = tile ? `<rect width="16" height="16" rx="3" fill="${NAVY}"/>` : "";
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="0 0 16 16">${bg}${pixelBullSvgBody(1)}</svg>`;
}
