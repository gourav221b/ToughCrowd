import Link from "next/link";
import { Frame } from "@/components/Frame";
export default function NotFound() { return <Frame><div className="page lonely"><h1>Page not found</h1><p>There is nothing at this address. <Link href="/#demo">Go to the demo</Link> or <Link href="/docs/">read the docs</Link>.</p></div></Frame>; }
