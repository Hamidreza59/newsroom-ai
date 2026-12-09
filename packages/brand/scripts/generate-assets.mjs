import fs from "node:fs";
import path from "node:path";
import sharp from "sharp";
import { INK, NAVY, TAGLINE, FONT, aeqoraSvg, bullBody, markSvg, nested, svgDoc, wordmarkText } from "./lib.mjs";

const root = path.resolve(import.meta.dirname, "../../..");
const pub = path.join(root, "services/web/public");
const brandDir = path.join(root, "brand");
fs.mkdirSync(pub, { recursive: true });
fs.mkdirSync(brandDir, { recursive: true });

const png = (svg, w, h) => sharp(Buffer.from(svg), { density: 300 }).resize(w, h).png().toBuffer();
const write = (dir, name, data) => fs.writeFileSync(path.join(dir, name), data);

function ico(entries) {
  const head = Buffer.alloc(6);
  head.writeUInt16LE(1, 2);
  head.writeUInt16LE(entries.length, 4);
  let offset = 6 + entries.length * 16;
  const dir = entries.map(({ size, data }) => {
    const e = Buffer.alloc(16);
    e[0] = size;
    e[1] = size;
    e.writeUInt16LE(1, 4);
    e.writeUInt16LE(32, 6);
    e.writeUInt32LE(data.length, 8);
    e.writeUInt32LE(offset, 12);
    offset += data.length;
    return e;
  });
  return Buffer.concat([head, ...dir, ...entries.map((e) => e.data)]);
}

write(pub, "icon.svg", markSvg(64));
write(pub, "favicon.ico", ico(await Promise.all([16, 32].map(async (size) => ({ size, data: await png(markSvg(size), size, size) })))));
const apple = svgDoc(180, 180, bullBody(150, 90, 90), NAVY);
write(pub, "apple-touch-icon.png", await png(apple, 180, 180));

const og = svgDoc(
  1200,
  630,
  nested(markSvg(200), 100, 215) +
    wordmarkText(340, 330, 96, "#F4F6FF") +
    `<text x="340" y="400" font-family="${FONT}" font-size="34" fill="#A3ADD3">${TAGLINE.replace("&", "&amp;")}</text>`,
  NAVY,
);
write(pub, "og-image.png", await png(og, 1200, 630));

write(brandDir, "youtube-avatar.png", await png(svgDoc(800, 800, bullBody(560, 400, 400), NAVY), 800, 800));
const banner = svgDoc(
  2560,
  1440,
  nested(markSvg(190), 1010, 570) +
    wordmarkText(1240, 700, 110, "#F4F6FF") +
    `<text x="1240" y="790" font-family="${FONT}" font-size="38" fill="#A3ADD3">${TAGLINE.replace("&", "&amp;")}</text>`,
  NAVY,
);
write(brandDir, "youtube-banner.png", await png(banner, 2560, 1440));

for (const [name, fill] of [["white", "#FFFFFF"], ["ink", INK]]) {
  const svg = aeqoraSvg(fill, 200);
  write(brandDir, `aeqora-wordmark-${name}.svg`, svg);
  const out = await sharp(Buffer.from(svg), { density: 300 })
    .resize({ width: 800 })
    .extend({ top: 60, bottom: 60, left: 60, right: 60, background: { r: 0, g: 0, b: 0, alpha: 0 } })
    .png()
    .toBuffer();
  write(brandDir, `aeqora-wordmark-${name}.png`, out);
}
