import React from "react";
import { spring, useCurrentFrame, useVideoConfig } from "remotion";
import { Logo } from "../components/Chrome";
import { body, color, display } from "../theme";
import type { Episode, Scene } from "../types";
import { fitSize } from "../fit";
import { reveal, SceneFrame, useSceneDuration } from "./SceneFrame";

const AMBER = "#FFB454";

/** Big-screen teaser shown while the anchor hands over to the analyst's studio. */
export const HandoffScene: React.FC<{ scene: Scene; episode: Episode }> = ({ scene, episode }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const host = episode.anchors.find((a) => a.id === "c")?.name ?? "Theo";
  const duration = useSceneDuration();
  const showAt = Math.max(0, duration - 72);
  if (frame < showAt) return null;
  const local = frame - showAt;
  const pop = spring({ frame: local - 6, fps, config: { damping: 13 } });
  return (
    <SceneFrame>
      <div style={{ position: "absolute", inset: 0, borderRadius: 28, overflow: "hidden",
                    background: `radial-gradient(900px 600px at 70% 30%, ${AMBER}33, #0A1519 70%)` }}>
        <div style={{ position: "absolute", left: 80, top: 90, display: "flex", alignItems: "center", gap: 16,
                      padding: "10px 26px", borderRadius: 999, border: `3px solid ${AMBER}`, color: AMBER,
                      fontFamily: body, fontWeight: 800, fontSize: 28, letterSpacing: 6, opacity: reveal(local, 2) }}>
          UP NEXT
        </div>
        <div style={{ position: "absolute", left: 80, top: 190, fontFamily: display, fontWeight: 700, fontSize: 112,
                      lineHeight: 1.02, color: color.text, opacity: pop, transform: `translateY(${(1 - pop) * 30}px)` }}>
          Deep Dive
          <br />
          <span style={{ color: AMBER }}>with {host}</span>
        </div>
        <div style={{ position: "absolute", left: 80, right: 80, bottom: 120, fontFamily: body, fontWeight: 600,
                      fontSize: fitSize(scene.headline, 1080, 38, 26, 2), color: color.muted, lineHeight: 1.25, opacity: reveal(local, 28) }}>
          {scene.headline}
        </div>
        <div style={{ position: "absolute", bottom: 30, right: 36, opacity: 0.8 }}>
          <Logo name={episode.showName} size={24} />
        </div>
      </div>
    </SceneFrame>
  );
};
