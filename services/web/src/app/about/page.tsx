import type { Metadata } from "next";
import { AeqoraWordmark } from "@newsroom/brand";
import { PageHeader } from "@/components/ui/Section";
import { siteConfig } from "@/site.config";

export const metadata: Metadata = {
  title: "About",
  description: `About ${siteConfig.name}, a daily markets, AI and tech news show from ${siteConfig.company}.`,
  openGraph: { title: "About" },
};

export default function AboutPage() {
  return (
    <>
      <PageHeader title="About" eyebrow={siteConfig.name} />
      <div className="card max-w-2xl space-y-4 p-6 text-sm leading-relaxed sm:p-8">
        <p>
          {siteConfig.name} explains the day&apos;s markets, AI, tech and biotech news in a few minutes, every day.
        </p>
        <p>{siteConfig.name} is produced by {siteConfig.company}.</p>
        <AeqoraWordmark height={22} />
        <p>
          Contact:{" "}
          <a href={`mailto:${siteConfig.contactEmail}`} className="underline hover:text-ink">
            {siteConfig.contactEmail}
          </a>
        </p>
        <p className="text-xs text-muted">
          Episodes are researched, written and voiced with AI tools; nothing on the show or site is financial advice.
        </p>
      </div>
    </>
  );
}
