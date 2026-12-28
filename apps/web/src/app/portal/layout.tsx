import { Spline_Sans, Spline_Sans_Mono } from "next/font/google";
import "./portal.css";

const sans = Spline_Sans({ subsets: ["latin"], variable: "--font-portal", display: "swap" });
const mono = Spline_Sans_Mono({ subsets: ["latin"], variable: "--font-portal-mono", display: "swap" });

/** The team workspace shares CodeX Central's look; the public site keeps its own. */
export default function PortalRoot({ children }: { children: React.ReactNode }) {
  return <div className={`portal ${sans.variable} ${mono.variable}`}>{children}</div>;
}
