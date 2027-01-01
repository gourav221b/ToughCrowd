"use client";
import { useEffect } from "react";

// Draws the diagrams after the page has loaded. Until then, and if this fails,
// the reader sees the diagram's text.
export function Diagrams() {
  useEffect(() => {
    const figures = [...document.querySelectorAll<HTMLElement>("[data-diagram]")];
    if (!figures.length) return;
    void import("mermaid").then(async ({ default: mermaid }) => {
      mermaid.initialize({ startOnLoad: false, securityLevel: "strict", theme: "base", themeVariables: { primaryColor: "#f4f6f8", primaryBorderColor: "#8a939e", primaryTextColor: "#171b21", lineColor: "#59626d", secondaryColor: "#e9effc", tertiaryColor: "#ffffff", fontFamily: "Schibsted Grotesk Variable, sans-serif" } });
      for (const [i, figure] of figures.entries()) {
        try { figure.innerHTML = (await mermaid.render(`diagram-${i}`, figure.dataset.diagram ?? "")).svg; } catch { /* the text stays */ }
      }
    });
  }, []);
  return null;
}
