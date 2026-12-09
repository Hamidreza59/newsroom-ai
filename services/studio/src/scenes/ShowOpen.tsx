import React from "react";
import { AbsoluteFill, Easing, interpolate, useCurrentFrame } from "remotion";
import { pixelBullRects } from "@newsroom/brand";
import { Background } from "../components/Chrome";
import { body, color, display, fmtDate, layout } from "../theme";
import type { Episode } from "../types";

const HIT = 120;
const CELL = 26;
const BULL = 16 * CELL;
const BULL_X = (layout.width - BULL) / 2;
const BULL_Y = 130;

const rand = (i: number, k = 0) => {
  const x = Math.sin(i * 127.1 + k * 311.7) * 43758.5453;
  return x - Math.floor(x);
};
const clamp01 = (v: number) => Math.max(0, Math.min(1, v));
const backOut = (t: number) => {
  const c = 1.9;
  return 1 + (c + 1) * Math.pow(t - 1, 3) + c * Math.pow(t - 1, 2);
};

const Rings: React.FC<{ frame: number }> = ({ frame }) => {
  const cx = layout.width / 2;
  const cy = BULL_Y + BULL / 2;
  const kicks = [30, 45, 60, 75, 90, 98, 105, 109, 112, 116, HIT];
  return (
    <svg width={layout.width} height={layout.height} style={{ position: "absolute", inset: 0 }}>
      <g opacity={interpolate(frame, [0, 30], [0, 1], { extrapolateRight: "clamp" })}>
        <circle cx={cx} cy={cy} r="300" fill="none" stroke={color.ai} strokeOpacity="0.5" strokeWidth="3"
                strokeDasharray="34 22" transform={`rotate(${frame * 0.8} ${cx} ${cy})`} />
        <circle cx={cx} cy={cy} r="350" fill="none" stroke={color.gold} strokeOpacity="0.4" strokeWidth="2"
                strokeDasharray="6 18" transform={`rotate(${-frame * 0.5} ${cx} ${cy})`} />
        <circle cx={cx} cy={cy} r="410" fill="none" stroke="#FFFFFF" strokeOpacity="0.08" strokeWidth="2" />
      </g>
      {kicks.map((k, i) => {
        const t = clamp01((frame - k) / 22);
        if (t <= 0 || t >= 1) return null;
        return <circle key={i} cx={cx} cy={cy} r={200 + t * 520} fill="none"
                       stroke={i === kicks.length - 1 ? "#FFFFFF" : color.gold}
                       strokeOpacity={(1 - t) * (i === kicks.length - 1 ? 0.9 : 0.35)}
                       strokeWidth={i === kicks.length - 1 ? 10 : 4} />;
      })}
      {Array.from({ length: 28 }).map((_, i) => {
        const speed = 1.2 + rand(i) * 2.6;
        const y = (layout.height + 40 - ((frame * speed + rand(i, 1) * 1200) % (layout.height + 80)));
        return <rect key={i} x={rand(i, 2) * layout.width} y={y} width="8" height="8"
                     fill={i % 3 ? color.ai : color.gold} opacity={0.12 + 0.25 * rand(i, 3)} />;
      })}
    </svg>
  );
};

const Bull: React.FC<{ frame: number }> = ({ frame }) => {
  const rects = pixelBullRects(CELL, BULL_X, BULL_Y);
  const sweep = interpolate(frame, [52, 92], [-300, BULL + 300], {
    extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.inOut(Easing.cubic),
  });
  const pop = 1 + 0.06 * Math.max(0, 1 - (frame - HIT) / 12) * (frame >= HIT ? 1 : 0);
  return (
    <svg width={layout.width} height={layout.height} style={{ position: "absolute", inset: 0 }}
         shapeRendering="crispEdges">
      <defs>
        <clipPath id="bullClip">
          {rects.map((r, i) => <rect key={i} x={r.x} y={r.y} width={r.w} height={r.w} />)}
        </clipPath>
        <linearGradient id="sweepGrad" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor="#fff" stopOpacity="0" />
          <stop offset="0.5" stopColor="#fff" stopOpacity="0.95" />
          <stop offset="1" stopColor="#fff" stopOpacity="0" />
        </linearGradient>
      </defs>
      <g transform={`translate(${layout.width / 2} ${BULL_Y + BULL / 2}) scale(${pop}) translate(${-layout.width / 2} ${-(BULL_Y + BULL / 2)})`}>
        {rects.map((r, i) => {
          const centre = Math.hypot(r.x - layout.width / 2, r.y - (BULL_Y + BULL / 2));
          const delay = rand(i) * 26 + centre / 22;
          const t = clamp01((frame - delay) / 16);
          const s = backOut(t);
          const ang = rand(i, 5) * Math.PI * 2;
          const far = (1 - t) * (180 + rand(i, 6) * 240);
          return (
            <rect key={i} x={r.x + Math.cos(ang) * far + CELL * (1 - s) / 2}
                  y={r.y + Math.sin(ang) * far + CELL * (1 - s) / 2}
                  width={CELL * s} height={CELL * s} fill={r.fill} opacity={clamp01(t * 2)} />
          );
        })}
        <g clipPath="url(#bullClip)">
          <rect x={BULL_X + sweep} y={BULL_Y - 40} width="160" height={BULL + 80} fill="url(#sweepGrad)"
                transform={`skewX(-18)`} style={{ transformOrigin: `${BULL_X + sweep}px ${BULL_Y}px` }} />
        </g>
      </g>
    </svg>
  );
};

const Wordmark: React.FC<{ frame: number; name: string }> = ({ frame, name }) => {
  const [first, second] = name.includes("&") ? name.split("&").map((s) => s.trim().toUpperCase()) : [name.toUpperCase(), ""];
  const chars = [...first, " & ", ...second];
  const slam = frame >= HIT ? backOut(clamp01((frame - HIT) / 12)) : 1;
  return (
    <div style={{ position: "absolute", left: 0, right: 0, top: BULL_Y + BULL + 36, textAlign: "center",
                  fontFamily: display, fontWeight: 700, fontSize: 132, letterSpacing: 8, lineHeight: 1,
                  color: color.text, transform: `scale(${0.94 + 0.06 * slam})`, whiteSpace: "pre" }}>
      {chars.map((ch, i) => {
        const at = 62 + i * 4;
        const t = clamp01((frame - at) / 8);
        const isAmp = ch === " & ";
        return (
          <span key={i} style={{ display: "inline-block", opacity: t, transform: `translateY(${(1 - t) * 40}px)`,
                                 color: isAmp ? color.gold : color.text,
                                 textShadow: frame >= HIT ? `0 0 ${40 * (1 - clamp01((frame - HIT) / 40))}px ${color.gold}` : "none" }}>
            {ch}
          </span>
        );
      })}
    </div>
  );
};

/** The identical show open: pixel bull assembles, wordmark lands on the final hit, date settles in. */
export const ShowOpen: React.FC<{ episode: Episode }> = ({ episode }) => {
  const frame = useCurrentFrame();
  const flash = interpolate(frame, [HIT - 1, HIT + 1, HIT + 14], [0, 0.55, 0], {
    extrapolateLeft: "clamp", extrapolateRight: "clamp",
  });
  const date = clamp01((frame - (HIT + 6)) / 16);
  const lineW = interpolate(frame, [HIT + 2, HIT + 24], [0, 560], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return (
    <AbsoluteFill style={{ background: color.bg0, overflow: "hidden" }}>
      <Background />
      <Rings frame={frame} />
      <Bull frame={frame} />
      <Wordmark frame={frame} name={episode.showName} />
      <div style={{ position: "absolute", left: (layout.width - lineW) / 2, top: BULL_Y + BULL + 190, width: lineW,
                    height: 5, borderRadius: 3, background: color.gold, boxShadow: `0 0 18px ${color.gold}` }} />
      <div style={{ position: "absolute", left: 0, right: 0, top: BULL_Y + BULL + 214, textAlign: "center",
                    fontFamily: body, fontWeight: 600, fontSize: 40, letterSpacing: 6, color: color.muted,
                    opacity: date, transform: `translateY(${(1 - date) * 16}px)` }}>
        {fmtDate(episode.date, { weekday: "long", month: "long", day: "numeric", year: "numeric" }).toUpperCase()}
      </div>
      <AbsoluteFill style={{ background: "#fff", opacity: flash }} />
    </AbsoluteFill>
  );
};
