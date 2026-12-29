import React from "react";
import { AbsoluteFill, interpolate, Sequence, useCurrentFrame } from "remotion";
import { AlertCard } from "./components/AlertCard";
import { AnalysisStudio, AnalystTag } from "./components/AnalysisStudio";
import { Header } from "./components/Chrome";
import { LowerThird } from "./components/LowerThird";
import { NewsroomSet, useCamera, WORLD } from "./components/Newsroom";
import { ClosedBar, Ticker } from "./components/Ticker";
import { Voice } from "./components/Voice";
import { HandoffScene } from "./scenes/HandoffScene";
import { IntroScene } from "./scenes/IntroScene";
import { MarketScene } from "./scenes/MarketScene";
import { NewsScene } from "./scenes/NewsScene";
import { ShowOpen } from "./scenes/ShowOpen";
import { OutroScene } from "./scenes/OutroScene";
import { SceneDurationProvider } from "./scenes/SceneFrame";
import { ColdOpenScene, ExplainerScene, QuizScene } from "./scenes/SegmentScenes";
import { color, display, layout } from "./theme";
import type { Episode, Scene } from "./types";

const AMBER = "#FFB454";

const LABELS: Record<string, string> = {
  coldopen: "TOP STORY", intro: "TODAY", market: "MARKETS", explainer: "AI IN 30 SECONDS",
  open: "", quiz: "DAILY QUIZ", outro: "THAT'S A WRAP", handoff: "UP NEXT", deep_dive: "DEEP DIVE",
};

export const sceneLabel = (s: Scene | undefined) =>
  !s ? "" : s.type === "news" ? `STORY ${s.index}/${s.total}` : LABELS[s.type] ?? "";

const SceneView: React.FC<{ episode: Episode; scene: Scene }> = ({ episode, scene }) => {
  switch (scene.type) {
    case "open":
      return null;
    case "coldopen":
      return <ColdOpenScene scene={scene} episode={episode} />;
    case "explainer":
      return <ExplainerScene scene={scene} />;
    case "quiz":
      return <QuizScene scene={scene} />;
    case "intro":
      return <IntroScene episode={episode} />;
    case "market":
      return <MarketScene episode={episode} scene={scene} />;
    case "news":
      return <NewsScene scene={scene} />;
    case "handoff":
      return <HandoffScene scene={scene} episode={episode} />;
    case "deep_dive":
      return null;
    case "outro":
      return <OutroScene episode={episode} />;
  }
};

export const TvContent: React.FC<{ episode: Episode }> = ({ episode }) => (
  <>
    {episode.scenes.map((scene, i) => (
      <Sequence key={i} from={scene.startFrame} durationInFrames={scene.durationInFrames} layout="none">
        <Sequence from={scene.alertFrames ?? 0} layout="none">
          <SceneDurationProvider value={scene.durationInFrames - (scene.alertFrames ?? 0)}>
            <SceneView episode={episode} scene={scene} />
          </SceneDurationProvider>
        </Sequence>
        {scene.alertFrames > 0 && <AlertCard scene={scene} />}
      </Sequence>
    ))}
  </>
);

const WIPE = 14;

/** Slanted colour slab that covers the cut between the news desk and the analysis studio. */
const StudioWipe: React.FC<{ at: number; label: string; tone: string }> = ({ at, label, tone }) => {
  const t = useCurrentFrame() - at;
  if (Math.abs(t) > WIPE) return null;
  const W = layout.width;
  const left = t < 0
    ? interpolate(t, [-WIPE, 0], [-1.7 * W, -0.35 * W])
    : interpolate(t, [0, WIPE], [-0.35 * W, 1.3 * W]);
  const text = interpolate(Math.abs(t), [0, 8], [1, 0], { extrapolateRight: "clamp" });
  return (
    <AbsoluteFill style={{ overflow: "hidden", pointerEvents: "none" }}>
      <div style={{ position: "absolute", top: -60, height: layout.height + 120, width: 1.7 * W, left,
                    transform: "skewX(-14deg)",
                    background: `linear-gradient(100deg, #0A1519 0%, ${tone} 55%, #0A1519 100%)`,
                    display: "flex", alignItems: "center", justifyContent: "center" }}>
        <div style={{ transform: "skewX(14deg)", opacity: text, fontFamily: display, fontWeight: 700, fontSize: 88,
                      letterSpacing: 10, color: "#0A1519", textTransform: "uppercase" }}>
          {label}
        </div>
      </div>
    </AbsoluteFill>
  );
};

export const DailyShow: React.FC<Episode> = (episode) => {
  const frame = useCurrentFrame();
  const current = [...episode.scenes].reverse().find((s) => frame >= s.startFrame);
  const camera = useCamera(episode);
  const fadeIn = interpolate(frame, [0, 12], [1, 0], { extrapolateRight: "clamp" });
  const open = episode.scenes.find((s) => s.type === "open");
  const openEnd = open ? open.startFrame + open.durationInFrames : 0;
  const dive = episode.scenes.find((s) => s.type === "deep_dive");
  const diveEnd = dive ? dive.startFrame + dive.durationInFrames : 0;
  const inDive = !!dive && frame >= dive.startFrame && frame < diveEnd;
  const host = episode.anchors.find((a) => a.id === "c")?.name ?? "Theo";
  return (
    <AbsoluteFill style={{ background: color.bg0, overflow: "hidden" }}>
      <Voice audioFile={episode.audioFile} mouths={episode.mouths ?? {}} captions={episode.captions}>
        {inDive && dive ? (
          <Sequence from={dive.startFrame} durationInFrames={dive.durationInFrames} layout="none">
            <AnalysisStudio scene={dive} seed={episode.date} />
            <AnalystTag scene={dive} name={host} frame={frame - dive.startFrame} />
          </Sequence>
        ) : (
          <div style={{ position: "absolute", left: 0, top: 0, width: WORLD.w, height: WORLD.h,
                        transformOrigin: "0 0", transform: camera.transform }}>
            <NewsroomSet episode={episode} tv={<TvContent episode={episode} />} />
          </div>
        )}
        <LowerThird captions={episode.captions} anchors={episode.anchors} />
      </Voice>
      <div style={{ opacity: camera.shot === "tv" && !inDive ? 0 : 1 }}>
        <Header showName={episode.showName} date={episode.date} label={sceneLabel(current)} />
      </div>
      {episode.marketClosed
        ? <ClosedBar holiday={episode.holiday} />
        : <Ticker quotes={episode.ticker} asOf={episode.market.asOf} sample={episode.market.sampleData} />}
      {open && frame < openEnd && <ShowOpen episode={episode} />}
      {open && <StudioWipe at={openEnd} label="" tone={color.gold} />}
      {dive && <StudioWipe at={dive.startFrame} label={`Deep Dive with ${host}`} tone={AMBER} />}
      {dive && <StudioWipe at={diveEnd} label="Back to the desk" tone={color.ai} />}
      <AbsoluteFill style={{ background: "#000", opacity: fadeIn }} />
    </AbsoluteFill>
  );
};
