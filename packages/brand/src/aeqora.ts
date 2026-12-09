export const aeqoraViewBox = "-2 4 152 42";
export const aeqoraStrokeWidth = 3.2;
export const aeqoraPaths = [
  "M20 11V29M20 20A9 9 0 1 0 2 20A9 9 0 1 0 20 20",
  "M27 20H45A9 9 0 1 0 42.9 25.8",
  "M70 11V31C70 38 76 38 80 35S86 32 89 36M70 20A9 9 0 1 0 52 20A9 9 0 1 0 70 20",
  "M110 20A9 9 0 1 0 92 20A9 9 0 1 0 110 20",
  "M115 29V11M115 21C115 14 120 11 125 12",
  "M146 11V29M146 20A9 9 0 1 0 128 20A9 9 0 1 0 146 20",
];

export function aeqoraSvg(color = "currentColor", height = 40) {
  const w = Math.round((height * 152) / 42);
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${height}" viewBox="${aeqoraViewBox}" fill="none" stroke="${color}" stroke-width="${aeqoraStrokeWidth}" stroke-linecap="round" stroke-linejoin="round">${aeqoraPaths.map((d) => `<path d="${d}"/>`).join("")}</svg>`;
}
