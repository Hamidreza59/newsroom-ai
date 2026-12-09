import React from "react";
import { color } from "./tokens";
import { pixelBullRects } from "./pixelBull";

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
      <svg width={size * 1.3} height={size * 1.3} viewBox="0 0 16 16" aria-hidden="true" shapeRendering="crispEdges">
        <rect width="16" height="16" rx="3.5" fill={color.bg0} />
        {pixelBullRects().map((r) => (
          <rect key={`${r.x}-${r.y}`} x={r.x} y={r.y} width={r.w} height={r.w} fill={r.fill} />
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
