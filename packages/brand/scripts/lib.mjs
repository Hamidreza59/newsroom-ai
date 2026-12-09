import { markSvg, pixelBullSvgBody, PIXEL_BULL_COLS, PIXEL_BULL_ROWS } from "../src/pixelBull.ts";
import { aeqoraSvg } from "../src/aeqora.ts";

export const NAVY = "#060A1A";
export const GOLD = "#FFC53D";
export const INK = "#0B1230";
export const TAGLINE = "Markets, AI, tech & biotech — explained daily";
export const FONT = "Helvetica Neue, Helvetica, Arial, sans-serif";
export { markSvg, aeqoraSvg };

export function bullBody(size, cx, cy) {
  const cell = size / PIXEL_BULL_COLS;
  return pixelBullSvgBody(cell, cx - size / 2, cy - (PIXEL_BULL_ROWS * cell) / 2);
}

export function wordmarkText(x, y, fs, fill, anchor = "start") {
  return `<text x="${x}" y="${y}" font-family="${FONT}" font-weight="700" font-size="${fs}" letter-spacing="${fs * 0.04}" fill="${fill}" text-anchor="${anchor}">BITS<tspan dx="${fs * 0.3}" fill="${GOLD}">&amp;</tspan><tspan dx="${fs * 0.3}">BULLS</tspan></text>`;
}

export function svgDoc(w, h, inner, bg) {
  const rect = bg ? `<rect width="${w}" height="${h}" fill="${bg}"/>` : "";
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}">${rect}${inner}</svg>`;
}

export function nested(svg, x, y) {
  return svg.replace("<svg ", `<svg x="${x}" y="${y}" `);
}

export function lockup(x, y, size, textFill) {
  const tile = nested(markSvg(size * 1.3), x, y);
  const fs = size;
  return tile + wordmarkText(x + size * 1.3 + size * 0.35, y + size * 1.3 * 0.5 + fs * 0.35, fs, textFill);
}
