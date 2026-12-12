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
  const isMock =
    process.env.IS_MOCK === "true" ||
    process.env.NEXT_PUBLIC_IS_MOCK === "true";

  return (
    <html lang="en">
      <body className="antialiased">
        <AppAdminShell isMock={isMock}>{children}</AppAdminShell>
      </body>
    </html>
  );
}
