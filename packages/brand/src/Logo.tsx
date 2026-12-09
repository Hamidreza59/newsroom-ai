import React from "react";
import { color } from "./tokens";
import { PIXEL_BULL_CELL, PIXEL_BULL_COLS, PIXEL_BULL_ROWS, pixelBullRects } from "./pixelBull";

export interface LogoProps {
  name: string;
  size?: number;
  fontFamily?: string;
  textColor?: string;
  markOnly?: boolean;
}

export const Logo: React.FC<LogoProps> = ({
  name,
  size = 40,
  fontFamily,
  textColor = color.text,
  markOnly = false,
}) => {
  const [first, second] = name.includes("&") ? name.split("&").map((s) => s.trim()) : [name, ""];
  return (
    <div style={{ display: "flex", alignItems: "center", gap: size * 0.35 }}>
      <svg width={size * 1.3} height={size * 1.3} viewBox="0 0 52 52" aria-hidden="true" shapeRendering="crispEdges">
        <rect x="1" y="1" width="50" height="50" rx="14" fill={color.bg0} stroke={color.gold} strokeOpacity="0.35" />
        {pixelBullRects(PIXEL_BULL_CELL, (52 - PIXEL_BULL_COLS * PIXEL_BULL_CELL) / 2, (52 - PIXEL_BULL_ROWS * PIXEL_BULL_CELL) / 2).map((r) => (
          <rect key={`${r.x}-${r.y}`} x={r.x} y={r.y} width={r.w + 0.06} height={r.w + 0.06} fill={r.fill} />
        ))}
      </svg>
      {!markOnly && (
        <div
          style={{
            fontFamily,
            fontWeight: 700,
            fontSize: size,
            color: textColor,
            letterSpacing: size * 0.04,
            lineHeight: 1,
          }}
        >
          {first.toUpperCase()}
          {second && (
            <>
              <span style={{ color: color.gold }}> &amp; </span>
              {second.toUpperCase()}
            </>
          )}
        </div>
      )}
    </div>
  );
};
