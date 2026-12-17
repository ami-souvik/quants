import fs from "node:fs";
import path from "node:path";
import { Card, PageHeader } from "@polaris-frame/ui";
import { MarkdownRenderer } from "@/components/MarkdownRenderer";

export const metadata = { title: "How It Works — Quants" };

function loadHowItWorksMarkdown(): string {
  const candidates = [
    path.join(process.cwd(), "content", "how-it-works.md"),
    path.join(process.cwd(), "dashboard", "content", "how-it-works.md"),
  ];
  for (const filePath of candidates) {
    if (fs.existsSync(filePath)) {
      return fs.readFileSync(filePath, "utf-8");
    }
  }
  return "# How the System Works\n\nDocumentation file (`content/how-it-works.md`) not found.";
}

export default function HowItWorksPage() {
  const markdown = loadHowItWorksMarkdown();

  return (
    <div className="space-y-4">
      <PageHeader
        title="How the System Works"
        badge={{ label: "SIX-LAYER AUTOPILOT", tone: "info" }}
        subtitle="Verified architecture, schedule, 14-rule gate, deterministic paper engine, and transaction costs"
      />
      <Card>
        <MarkdownRenderer content={markdown} />
      </Card>
    </div>
  );
}
