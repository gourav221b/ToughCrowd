import "@fontsource-variable/schibsted-grotesk";
import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";
import { SITE } from "@/lib/site";
import "./globals.css";

const title = "Tough Crowd: test your AI agent with simulated customers";
const description = "Tough Crowd sends simulated customers to your AI agent, checks every reply against your rules and shows the exact message where it went wrong. Open source, with a live demo.";

export const metadata: Metadata = {
  metadataBase: new URL(SITE),
  title: { default: title, template: "%s | Tough Crowd" },
  description,
  alternates: { canonical: "./" },
  openGraph: { type: "website", siteName: "Tough Crowd", title, description, url: "/", images: [{ url: "/share.png", width: 1200, height: 630, alt: "A test result: the agent broke 3 of 6 rules, shown with the message that broke each one" }] },
  twitter: { card: "summary_large_image", title, description, images: ["/share.png"] },
};
export const viewport: Viewport = { themeColor: "#ffffff", width: "device-width", initialScale: 1 };

export default function Layout({ children }: { children: ReactNode }) {
  return <html lang="en"><body>{children}</body></html>;
}
