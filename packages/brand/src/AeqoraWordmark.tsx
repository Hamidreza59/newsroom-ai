import React from "react";
import { aeqoraPaths, aeqoraWidth, aeqoraStrokeWidth, aeqoraViewBox } from "./aeqora";

export interface AeqoraWordmarkProps {
  height?: number;
  color?: string;
  title?: string;
}

export const AeqoraWordmark: React.FC<AeqoraWordmarkProps> = ({ height = 20, color = "currentColor", title = "Aeqora" }) => (
  <svg
    role="img"
    aria-label={title}
    height={height}
    width={(height * aeqoraWidth) / 42}
    viewBox={aeqoraViewBox}
    fill="none"
    stroke={color}
    strokeWidth={aeqoraStrokeWidth}
    strokeLinecap="round"
    strokeLinejoin="round"
  >
    {aeqoraPaths.map((d) => (
      <path key={d} d={d} />
    ))}
  </svg>
);
