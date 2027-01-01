import type { Metadata } from "next";
import { Frame } from "@/components/Frame";
import { Workshop } from "@/components/Workshop";

export const metadata: Metadata = { title: "Test your own agent", description: "Connect a prompt, an OpenAI-style endpoint or any JSON API, write rules in plain words and run simulated customers against it with your own model key." };
export default function Page() { return <Frame><Workshop /></Frame>; }
