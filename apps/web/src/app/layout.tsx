import type { Metadata } from "next";
import "./globals.css";
import "./interview-room.css";
import "./interview-scorecard.css";
export const metadata: Metadata = {
  title: "InterviewOps — Prepare with evidence",
  description:
    "Personalized preparation and adaptive mock interviews for software and AI engineers.",
};
export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
