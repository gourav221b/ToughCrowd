import type { Metadata } from "next";
import { Frame } from "@/components/Frame";
import { RunView } from "@/components/RunView";

export const metadata: Metadata = { title: "Test result", robots: { index: false } };
export default function Page() { return <Frame><RunView /></Frame>; }
