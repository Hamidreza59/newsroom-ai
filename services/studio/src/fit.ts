/** Largest font size (stepping down to a floor) at which `text` wraps to at most `maxLines`. */
export const fitSize = (text: string, width: number, base: number, floor: number, maxLines: number,
                        charWidth = 0.52) => {
  for (let size = base; size >= floor; size -= 2) {
    const perLine = Math.floor(width / (size * charWidth));
    let lines = 1;
    let used = 0;
    for (const word of text.split(/\s+/)) {
      const len = word.length;
      if (used > 0 && used + 1 + len > perLine) {
        lines++;
        used = len;
      } else {
        used += (used > 0 ? 1 : 0) + len;
      }
    }
    if (lines <= maxLines) return size;
  }
  return floor;
};
