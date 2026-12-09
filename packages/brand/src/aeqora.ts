export const aeqoraWidth = 138;
export const aeqoraViewBox = `-2 4 ${aeqoraWidth} 42`;
export const aeqoraStrokeWidth = 3.2;
export const aeqoraPaths = [
  "M20 11V29M20 20A9 9 0 1 0 2 20A9 9 0 1 0 20 20",
  "M27 20H45A9 9 0 1 0 42.9 25.8",
  "M70 11V30C70 36 74 37 77 34.5M70 20A9 9 0 1 0 52 20A9 9 0 1 0 70 20",
  "M95 20A9 9 0 1 0 77 20A9 9 0 1 0 95 20",
  "M100 29V11M100 21C100 14 105 11 110 12",
  "M134 11V29M134 20A9 9 0 1 0 116 20A9 9 0 1 0 134 20",
];

export function aeqoraSvg(color = "currentColor", height = 40) {
  const w = Math.round((height * aeqoraWidth) / 42);
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${height}" viewBox="${aeqoraViewBox}" fill="none" stroke="${color}" stroke-width="${aeqoraStrokeWidth}" stroke-linecap="round" stroke-linejoin="round">${aeqoraPaths.map((d) => `<path d="${d}"/>`).join("")}</svg>`;
}
