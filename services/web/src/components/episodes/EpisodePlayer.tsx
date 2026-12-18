"use client";

import { Play } from "lucide-react";
import { useState } from "react";
import { EpisodeMedia } from "./EpisodeMedia";
import type { Chapter } from "@/lib/contract";

const toSeconds = (t: string) => t.split(":").reduce((acc, p) => acc * 60 + Number(p), 0);

export function EpisodePlayer({
  youtubeId,
  youtubeUrl,
  thumbnailUrl,
  title,
  chapters,
}: {
  youtubeId: string | null;
  youtubeUrl: string | null;
  thumbnailUrl: string | null;
  title: string;
  chapters: Chapter[];
}) {
  const [start, setStart] = useState<number | undefined>();
  const seekable = Boolean(youtubeId);
  const hasMedia = seekable || Boolean(youtubeUrl) || Boolean(thumbnailUrl);

  return (
    <div className={hasMedia && chapters.length > 0 ? "grid gap-6 lg:grid-cols-[1fr_320px]" : "grid gap-6"}>
      {hasMedia && (
        <div className="card overflow-hidden">
          <EpisodeMedia youtubeId={youtubeId} youtubeUrl={youtubeUrl} thumbnailUrl={thumbnailUrl} title={title} start={start} />
        </div>
      )}
      {chapters.length > 0 && (
        <nav aria-label="Chapters" className="card max-h-[420px] overflow-y-auto p-2">
          <h2 className="eyebrow px-3 pb-2 pt-3">Chapters</h2>
          <ol>
            {chapters.map((c) => (
              <li key={c.time + c.title}>
                <button
                  type="button"
                  onClick={() => setStart(toSeconds(c.time))}
                  disabled={!seekable}
                  className="flex w-full items-start gap-3 rounded-lg px-3 py-2.5 text-left text-sm hover:bg-surface-2 disabled:cursor-default disabled:hover:bg-transparent"
                >
                  <span className="num mt-0.5 inline-flex shrink-0 items-center gap-1 text-xs text-gold">
                    {seekable && <Play size={9} fill="currentColor" aria-hidden="true" />}
                    {c.time}
                  </span>
                  <span>{c.title}</span>
                </button>
              </li>
            ))}
          </ol>
        </nav>
      )}
    </div>
  );
}
