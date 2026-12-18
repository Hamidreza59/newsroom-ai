import { Play } from "lucide-react";
import { mediaUrl } from "@/lib/env";

export function EpisodeMedia({
  youtubeId,
  youtubeUrl,
  thumbnailUrl,
  title,
  start,
}: {
  youtubeId: string | null | undefined;
  youtubeUrl: string | null | undefined;
  thumbnailUrl: string | null | undefined;
  title: string;
  start?: number;
}) {
  if (youtubeId) {
    const params = start ? `?start=${start}&autoplay=1` : "";
    return (
      <div className="aspect-video w-full bg-black">
        <iframe
          key={start ?? 0}
          src={`https://www.youtube-nocookie.com/embed/${encodeURIComponent(youtubeId)}${params}`}
          title={title}
          loading="lazy"
          className="h-full w-full border-0"
          allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
          referrerPolicy="strict-origin-when-cross-origin"
          allowFullScreen
        />
      </div>
    );
  }
  const thumb = mediaUrl(thumbnailUrl ?? null);
  if (!thumb) return null;
  return (
    <div className="relative aspect-video w-full overflow-hidden bg-surface-2">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={thumb} alt="" className="h-full w-full object-cover" loading="lazy" />
      {youtubeUrl && (
        <a
          href={youtubeUrl}
          target="_blank"
          rel="noopener noreferrer"
          className="absolute inset-0 flex items-center justify-center bg-black/30 transition-colors hover:bg-black/40"
        >
          <span className="inline-flex items-center gap-2 rounded-lg bg-gold px-5 py-2.5 text-sm font-semibold text-[#060a1a]">
            <Play size={14} fill="currentColor" aria-hidden="true" /> Watch on YouTube
          </span>
        </a>
      )}
    </div>
  );
}
