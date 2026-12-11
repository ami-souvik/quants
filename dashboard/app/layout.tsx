import type { Metadata } from "next";
import "./globals.css";
import { AppAdminShell } from "@/components/AppAdminShell";

export const metadata: Metadata = {
  title: "Quants",
  description: "Multi-agent paper-trading dashboard for Indian equities (NSE)",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body className="antialiased">
        <AppAdminShell>{children}</AppAdminShell>
      </body>
    </html>
  );
}
