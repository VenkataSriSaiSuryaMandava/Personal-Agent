import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";
import "./premium.css";
import "./unified-theme.css";

export const metadata: Metadata = {
  title: "Aegis | Personal Agent",
  description:
    "A privacy-first personal AI agent and productivity workspace.",
};

export default function RootLayout({
  children,
}: {
  children: ReactNode;
}) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
