const contactEmail = "hello@aeqora.ai";
const youtubeChannelUrl = "https://www.youtube.com/@BitsAndBulls.show.1";

export const siteConfig = {
  name: "Bits & Bulls",
  company: "Aeqora LLC",
  contactEmail,
  youtubeChannelUrl,
  tagline: "Markets, AI, tech & biotech — explained daily",
  description:
    "Daily markets, AI, tech and biotech news, an AI-produced video show and weekly explainers.",
  nav: [
    { href: "/", label: "Home" },
    { href: "/markets", label: "Markets" },
    { href: "/ai", label: "AI" },
    { href: "/ai-finance", label: "AI in Finance" },
    { href: "/tech", label: "Tech" },
    { href: "/biotech", label: "Biotech" },
    { href: "/innovation", label: "AI Innovation" },
    { href: "/episodes", label: "Episodes" },
  ],
  social: [
    { label: "YouTube", href: youtubeChannelUrl },
    { label: "X", href: "#" },
    { label: "LinkedIn", href: "#" },
  ],
  footerLinks: [
    { label: "About", href: "/about" },
    { label: "Methodology", href: "#" },
    { label: "Contact", href: `mailto:${contactEmail}` },
  ],
} as const;
