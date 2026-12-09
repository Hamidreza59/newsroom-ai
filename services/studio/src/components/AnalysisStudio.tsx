import React, { useMemo } from "react";
import { Easing, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { body, color, display, layout } from "../theme";
import type { Scene } from "../types";
import { Pill } from "./Chrome";
import { LineChart } from "./Charts";
import { WORLD } from "./Newsroom";
import { Presenter } from "./Presenter";
import { useVoice } from "./Voice";

const AMBER = "#FFB454";
const TEAL = color.teal;
const SEAT_X = 600;
const SIZE = 380;
const SCALE = SIZE / 400;
const TOP = 770 - 592 * SCALE;
const TABLE = { left: 340, right: 860, back: 722, front: 790, edge: 812, bottom: 968 } as const;
const SCREEN = { x: 1010, y: 190, w: 820 } as const;
const SCREEN_H = (layout.contentH * SCREEN.w) / layout.contentW;

const rand = (i: number) => {
  const x = Math.sin(i * 91.7 + 17.3) * 43758.5453;
  return x - Math.floor(x);
};

const BOOKS = ["#8C3B2E", "#2F5D62", "#C79A3B", "#3E4C7A", "#6B7F52", "#A4583C", "#31303A"];

const Backdrop: React.FC = () => {
  const frame = useCurrentFrame();
  return (
    <svg width={WORLD.w} height={WORLD.h} style={{ position: "absolute", inset: 0 }}>
      <defs>
        <linearGradient id="dWall" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#10272B" />
          <stop offset="1" stopColor="#0A1519" />
        </linearGradient>
        <linearGradient id="dWood" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#3A281B" />
          <stop offset="1" stopColor="#1E140D" />
        </linearGradient>
        <linearGradient id="dFloor" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#2A1D14" />
          <stop offset="1" stopColor="#0C0806" />
        </linearGradient>
        <radialGradient id="dLamp" cx="0.5" cy="0" r="1">
          <stop offset="0" stopColor={AMBER} stopOpacity="0.38" />
          <stop offset="1" stopColor={AMBER} stopOpacity="0" />
        </radialGradient>
      </defs>
      <rect x="0" y="0" width={WORLD.w} height={WORLD.floorY} fill="url(#dWall)" />
      <rect x="0" y="0" width={WORLD.w} height="54" fill="#070D10" />
      {Array.from({ length: 22 }).map((_, i) => (
        <rect key={i} x={i * 46} y="54" width="40" height={WORLD.floorY - 54} fill="url(#dWood)"
              opacity={0.55 + 0.35 * rand(i)} />
      ))}
      <rect x="0" y="54" width="940" height={WORLD.floorY - 54} fill="#000" opacity="0.16" />
      <rect x="930" y="54" width="12" height={WORLD.floorY - 54} fill={AMBER} opacity="0.55" />
      <rect x="930" y="54" width="60" height={WORLD.floorY - 54} fill={AMBER} opacity="0.06" />
      <rect x={SCREEN.x - 60} y={SCREEN.y - 50} width={SCREEN.w + 120} height={SCREEN_H + 100} rx="26"
            fill="#0B1B1F" stroke={TEAL} strokeOpacity="0.35" strokeWidth="3" />
      <rect x={SCREEN.x - 60} y={SCREEN.y - 50} width={SCREEN.w + 120} height={SCREEN_H + 100} rx="26"
            fill={TEAL} opacity="0.05" />
      {[1100, 1350, 1600, 1820].map((x, i) => (
        <line key={x} x1={x} y1="54" x2={x} y2={SCREEN.y - 52} stroke={TEAL} strokeOpacity="0.25"
              strokeWidth="2" strokeDasharray={`${8 + i * 3} 10`} />
      ))}
      <g transform="translate(70 150)">
        <rect x="0" y="260" width="360" height="14" rx="3" fill="#6A4A30" />
        <rect x="0" y="0" width="360" height="14" rx="3" fill="#6A4A30" />
        {Array.from({ length: 14 }).map((_, i) => {
          const h = 70 + rand(i + 3) * 60;
          return <rect key={i} x={10 + i * 24} y={260 - h} width="20" height={h} rx="2"
                       fill={BOOKS[i % BOOKS.length]} />;
        })}
        {Array.from({ length: 12 }).map((_, i) => {
          const h = 60 + rand(i + 40) * 70;
          return <rect key={i} x={14 + i * 26} y={14 + (140 - h)} width="22" height={h} rx="2"
                       fill={BOOKS[(i + 3) % BOOKS.length]} />;
        })}
        <g transform="translate(322 150)">
          <rect x="-16" y="-8" width="32" height="44" rx="6" fill="#B96B45" />
          {[-30, -12, 8, 26].map((a, i) => (
            <path key={i} d={`M0 -8 Q${a * 1.2} -60 ${a * 2} -${78 - i * 6}`} stroke="#4E8F58" strokeWidth="9"
                  strokeLinecap="round" fill="none" />
          ))}
        </g>
      </g>
      {[300, 640, 940].map((x, i) => {
        const sway = Math.sin(frame / 60 + i) * 1.2;
        return (
          <g key={x}>
            <line x1={x} y1="54" x2={x + sway} y2="150" stroke="#0B0F12" strokeWidth="3" />
            <path d={`M${x + sway - 34} 168 Q${x + sway} 118 ${x + sway + 34} 168 Z`} fill="#1B1511"
                  stroke={AMBER} strokeOpacity="0.6" strokeWidth="2" />
            <polygon points={`${x + sway - 30},168 ${x + sway + 30},168 ${x + sway + 190},${WORLD.floorY}
                              ${x + sway - 190},${WORLD.floorY}`} fill="url(#dLamp)" opacity="0.5" />
            <ellipse cx={x + sway} cy="170" rx="22" ry="6" fill={AMBER} opacity="0.9" />
          </g>
        );
      })}
      <rect x="0" y={WORLD.floorY} width={WORLD.w} height={WORLD.h - WORLD.floorY} fill="url(#dFloor)" />
      <rect x="0" y={WORLD.floorY - 6} width={WORLD.w} height="6" fill="#0A0605" />
      {Array.from({ length: 18 }).map((_, i) => {
        const x = -300 + i * 160;
        return <line key={i} x1={960 + (x - 960) * 0.4} y1={WORLD.floorY} x2={x} y2={WORLD.h} stroke="#000"
                     strokeOpacity="0.35" strokeWidth="2" />;
      })}
      <ellipse cx="600" cy="905" rx="470" ry="86" fill="#17302F" />
      <ellipse cx="600" cy="905" rx="470" ry="86" fill="none" stroke={AMBER} strokeOpacity="0.4" strokeWidth="4" />
      <ellipse cx="600" cy="905" rx="400" ry="70" fill="none" stroke={TEAL} strokeOpacity="0.25" strokeWidth="2" />
      <ellipse cx="1420" cy="880" rx="300" ry="26" fill="#000" opacity="0.45" />
    </svg>
  );
};

const KeyPoints: React.FC<{ scene: Scene }> = ({ scene }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const labels = ["WHAT HAPPENED", "WHY IT MATTERS", "WATCH NEXT"];
  const at = [0.1, 0.34, 0.6];
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 26, marginTop: 30 }}>
      {scene.bullets.slice(0, 3).map((p, i) => {
        const s = spring({ frame: frame - Math.round(scene.durationInFrames * at[i]), fps,
                           config: { damping: 15 } });
        return (
          <div key={i} style={{ display: "flex", alignItems: "center", gap: 28, opacity: s,
                                transform: `translateX(${(1 - s) * 60}px)` }}>
            <div style={{ width: 84, height: 84, borderRadius: 24, background: `${AMBER}22`,
                          border: `3px solid ${AMBER}`, display: "flex", alignItems: "center",
                          justifyContent: "center", fontFamily: display, fontWeight: 700, fontSize: 44,
                          color: AMBER, flexShrink: 0 }}>
              {i + 1}
            </div>
            <div>
              <div style={{ fontFamily: body, fontWeight: 700, fontSize: 24, letterSpacing: 4, color: TEAL }}>
                {labels[i]}
              </div>
              <div style={{ fontFamily: body, fontWeight: 600, fontSize: 40, color: color.text, lineHeight: 1.18 }}>
                {p}
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
};

const ChartPanel: React.FC<{ scene: Scene }> = ({ scene }) => {
  const frame = useCurrentFrame();
  const q = scene.chart!;
  const up = q.changePct >= 0;
  const tone = up ? color.up : color.down;
  const t = interpolate(frame, [6, 26], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return (
    <div style={{ marginTop: 18, opacity: t }}>
      <div style={{ display: "flex", alignItems: "baseline", gap: 26, fontFamily: body }}>
        <div style={{ fontFamily: display, fontSize: 52, fontWeight: 700, color: color.text }}>{q.name}</div>
        <div style={{ fontSize: 44, fontWeight: 700, color: tone }}>
          {up ? "▲" : "▼"} {Math.abs(q.changePct).toFixed(1)}%
        </div>
        <div style={{ fontSize: 34, color: color.muted, fontWeight: 600 }}>
          {q.price.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
        </div>
      </div>
      <LineChart quote={{ ...q, series: q.series }} width={1100} height={400} delay={10} />
    </div>
  );
};

const ScreenContent: React.FC<{ scene: Scene }> = ({ scene }) => {
  const frame = useCurrentFrame();
  return (
    <div style={{ position: "absolute", inset: 0, padding: "40px 54px", boxSizing: "border-box",
                  background: `radial-gradient(900px 600px at 20% 10%, #12343A, #081216)` }}>
      <div style={{ display: "flex", alignItems: "center", gap: 18 }}>
        <Pill text="Deep Dive" fg={AMBER} />
        <div style={{ fontFamily: body, fontSize: 24, fontWeight: 600, color: color.muted, letterSpacing: 2 }}>
          {scene.source}
        </div>
      </div>
      <div style={{ marginTop: 22, fontFamily: display, fontSize: 54, fontWeight: 700, lineHeight: 1.08,
                    color: color.text, maxWidth: 1100,
                    opacity: interpolate(frame, [0, 14], [0, 1], { extrapolateRight: "clamp" }) }}>
        {scene.headline}
      </div>
      {scene.chart ? <ChartPanel scene={scene} /> : <KeyPoints scene={scene} />}
    </div>
  );
};

const Screen: React.FC<{ scene: Scene }> = ({ scene }) => {
  const scale = SCREEN.w / layout.contentW;
  return (
    <div style={{ position: "absolute", left: SCREEN.x - 14, top: SCREEN.y - 14, width: SCREEN.w + 28,
                  height: SCREEN_H + 28, borderRadius: 16, background: "#090D0F", border: "3px solid #1F2A2E",
                  boxShadow: `0 0 90px ${TEAL}33, 0 30px 60px rgba(0,0,0,0.6)` }}>
      <div style={{ position: "absolute", left: 11, top: 11, width: SCREEN.w, height: SCREEN_H, overflow: "hidden",
                    borderRadius: 6 }}>
        <div style={{ position: "absolute", left: 0, top: 0, width: layout.contentW, height: layout.contentH,
                      transform: `scale(${scale})`, transformOrigin: "0 0" }}>
          <ScreenContent scene={scene} />
        </div>
        <div style={{ position: "absolute", inset: 0, pointerEvents: "none",
                      background: "linear-gradient(120deg, rgba(255,255,255,0.08), transparent 35%)" }} />
      </div>
    </div>
  );
};

const Table: React.FC<{ part: "back" | "front" }> = ({ part }) => {
  const { left, right, back, front, edge, bottom } = TABLE;
  const mid = (left + right) / 2;
  return (
    <svg width={WORLD.w} height={WORLD.h} style={{ position: "absolute", inset: 0 }}>
      <defs>
        <linearGradient id="tTop" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#8A5A3B" />
          <stop offset="1" stopColor="#B07A52" />
        </linearGradient>
        <linearGradient id="tFront" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#3B2616" />
          <stop offset="1" stopColor="#1B110A" />
        </linearGradient>
      </defs>
      {part === "back" ? (
        <g>
          <path d={`M${left + 40} ${back} Q${mid} ${back - 12} ${right - 40} ${back} L${right} ${front}
                    Q${mid} ${front + 16} ${left} ${front} Z`} fill="url(#tTop)" />
          <path d={`M${left + 60} ${back + 8} Q${mid} ${back - 2} ${right - 60} ${back + 8}`}
                stroke="#FFFFFF" strokeOpacity="0.18" strokeWidth="3" fill="none" />
          <g transform={`translate(${right - 120} ${back - 22})`}>
            <rect x="0" y="0" width="34" height="40" rx="6" fill="#F1ECE2" />
            <path d="M34 10 q14 0 14 11 q0 11 -14 11" stroke="#F1ECE2" strokeWidth="5" fill="none" />
            <rect x="6" y="12" width="22" height="8" rx="3" fill={AMBER} />
          </g>
          <g transform={`translate(${left + 70} ${back + 14}) rotate(-6)`}>
            <rect width="74" height="48" rx="2" fill="#FFFFFF" />
            {[10, 18, 26, 34].map((y) => <rect key={y} x="10" y={y} width="46" height="3" fill="#C9C2B4" />)}
            <rect x="52" y="-6" width="26" height="6" rx="3" fill={TEAL} />
          </g>
        </g>
      ) : (
        <g>
          <path d={`M${left} ${front} Q${mid} ${front + 16} ${right} ${front} L${right - 6} ${edge + 2}
                    Q${mid} ${edge + 20} ${left + 6} ${edge + 2} Z`} fill="#D8C2A6" />
          <path d={`M${left + 40} ${edge} Q${mid} ${edge + 18} ${right - 40} ${edge} L${right - 56} ${bottom}
                    Q${mid} ${bottom + 20} ${left + 56} ${bottom} Z`} fill="url(#tFront)" />
          <path d={`M${left + 6} ${edge + 2} Q${mid} ${edge + 20} ${right - 6} ${edge + 2}`} stroke={AMBER}
                strokeWidth="4" fill="none" />
          <path d={`M${left + 70} ${bottom - 24} Q${mid} ${bottom - 6} ${right - 70} ${bottom - 24}`}
                stroke={TEAL} strokeWidth="4" fill="none" opacity="0.7" />
        </g>
      )}
    </svg>
  );
};

const TheoSeat: React.FC<{ part: "body" | "hands"; seed: string }> = ({ part, seed }) => {
  const frame = useCurrentFrame();
  const voice = useVoice();
  const pulse = Math.max(0, Math.min(1, (Math.sin(frame / 95) - 0.55) * 4));
  const look = 0.12 + 0.55 * pulse;
  return (
    <div style={{ position: "absolute", left: SEAT_X - SIZE / 2, top: TOP }}>
      <Presenter id="c" mouth={voice.c} look={look} speaking={voice.speaker === "c"} size={SIZE}
                 seed={seed} part={part} delivery={voice.delivery.c} />
    </div>
  );
};

type Pose = { x: number; y: number; z: number };

const POSES: { at: number; pose: Pose }[] = [
  { at: 0, pose: { x: 960, y: 540, z: 1 } },
  { at: 0.14, pose: { x: 700, y: 560, z: 1.75 } },
  { at: 0.44, pose: { x: 1330, y: 470, z: 1.85 } },
  { at: 0.72, pose: { x: 900, y: 540, z: 1.28 } },
];
const BLEND = 26;

const useStudioCamera = (duration: number) => {
  const frame = useCurrentFrame();
  const poses = useMemo(() => POSES.map((p) => ({ ...p, start: Math.round(p.at * duration) })), [duration]);
  let i = 0;
  while (i + 1 < poses.length && poses[i + 1].start <= frame) i++;
  const cur = poses[i];
  const prev = poses[Math.max(0, i - 1)];
  const t = interpolate(frame - cur.start, [0, BLEND], [0, 1], {
    extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.inOut(Easing.cubic),
  });
  const mix = (k: keyof Pose) => (i === 0 ? cur.pose[k] : prev.pose[k] + (cur.pose[k] - prev.pose[k]) * t);
  const drift = interpolate(frame - cur.start, [0, 240], [0, 1], { extrapolateRight: "clamp" });
  const z = mix("z") * (1 + 0.03 * drift);
  const halfW = WORLD.w / 2 / z;
  const halfH = WORLD.h / 2 / z;
  const cx = Math.min(WORLD.w - halfW, Math.max(halfW, mix("x") + (drift - 0.5) * 10));
  const cy = Math.min(WORLD.h - halfH, Math.max(halfH, mix("y")));
  return `scale(${z}) translate(${WORLD.w / 2 / z - cx}px, ${WORLD.h / 2 / z - cy}px)`;
};

export const AnalysisStudio: React.FC<{ scene: Scene; name: string; seed: string }> = ({ scene, name, seed }) => {
  const transform = useStudioCamera(scene.durationInFrames);
  const voice = useVoice();
  const speaking = voice.speaker === "c";
  return (
    <div style={{ position: "absolute", left: 0, top: 0, width: WORLD.w, height: WORLD.h, transformOrigin: "0 0",
                  transform, fontFamily: body }}>
      <Backdrop />
      <Screen scene={scene} />
      <div style={{ position: "absolute", left: SEAT_X - 280, top: 380, width: 560, height: 560,
                    background: `radial-gradient(closest-side, rgba(255,214,160,${speaking ? 0.2 : 0.11}), transparent 72%)` }} />
      <TheoSeat part="body" seed={seed} />
      <Table part="back" />
      <TheoSeat part="hands" seed={seed} />
      <Table part="front" />
      <div style={{ position: "absolute", left: TABLE.left + 120, top: TABLE.edge + 40, width: TABLE.right - TABLE.left - 240,
                    textAlign: "center", fontFamily: display, fontWeight: 700, fontSize: 30, letterSpacing: 8,
                    color: AMBER, opacity: 0.85 }}>
        {name.toUpperCase()}
      </div>
    </div>
  );
};

export const AnalystTag: React.FC<{ scene: Scene; name: string; frame: number }> = ({ name, frame, scene }) => {
  const inT = interpolate(frame, [22, 40], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp",
                                                      easing: Easing.out(Easing.cubic) });
  const outT = interpolate(frame, [scene.durationInFrames - 26, scene.durationInFrames - 8], [1, 0],
                           { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const t = Math.min(inT, outT);
  return (
    <div style={{ position: "absolute", left: 56, bottom: layout.tickerH + 170, opacity: t,
                  transform: `translateX(${(1 - t) * -80}px)`, display: "flex", alignItems: "stretch",
                  borderRadius: 14, overflow: "hidden", boxShadow: "0 12px 40px rgba(0,0,0,0.5)",
                  border: `1.5px solid ${color.panelBorder}`, background: "rgba(6,12,14,0.9)" }}>
      <div style={{ background: AMBER, color: "#1A1208", fontFamily: display, fontWeight: 700, fontSize: 30,
                    letterSpacing: 4, padding: "0 22px", display: "flex", alignItems: "center" }}>
        {name.toUpperCase()}
      </div>
      <div style={{ padding: "12px 24px", fontFamily: body, color: color.text, fontSize: 28, fontWeight: 600 }}>
        Senior Analyst<span style={{ color: AMBER }}> · </span>Deep Dive
      </div>
    </div>
  );
};
