import React from "react";
import { AbsoluteFill } from "remotion";
import { AnalysisStudio } from "./components/AnalysisStudio";
import { NewsroomSet } from "./components/Newsroom";
import { Voice } from "./components/Voice";
import sample from "./sample-episode.json";
import type { Episode, Scene } from "./types";

export type RigProps = { who: "a" | "b" | "c"; text: string; speaking: boolean };

const SPOTS = { a: { x: 400, y: 640 }, b: { x: 700, y: 640 } } as const;
const episode = sample as unknown as Episode;

/** Dev-only close-up of one presenter's torso, arms and hands, for checking the rig at any frame. */
export const RigPreview: React.FC<RigProps> = ({ who, text, speaking }) => {
  const captions = speaking ? [{ text, speaker: who, startFrame: 0, endFrame: 100000 }] : [];
  const dive = episode.scenes.find((s) => s.type === "deep_dive") as Scene;
  return (
    <AbsoluteFill style={{ background: "#000", overflow: "hidden" }}>
      <Voice audioFile={null} mouths={{}} captions={captions}>
        {who === "c" ? (
          <div style={{ position: "absolute", inset: 0, transformOrigin: "0 0",
                        transform: "scale(2.1) translate(-300px, -480px)" }}>
            <AnalysisStudio scene={{ ...dive, durationInFrames: 100000 }} seed="rig" poseOverride="none" />
          </div>
        ) : (
          <div style={{ position: "absolute", left: 0, top: 0, width: 1920, height: 1080, transformOrigin: "0 0",
                        transform: `scale(2.1) translate(${-(SPOTS[who].x - 250)}px, -480px)` }}>
            <NewsroomSet episode={episode} tv={null} />
          </div>
        )}
      </Voice>
    </AbsoluteFill>
  );
};
