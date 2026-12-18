"use client";

import { useState } from "react";

interface Props {
  data: unknown;
}

export function CopyAnalysisButton({ data }: Props) {
  const [copied, setCopied] = useState(false);

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(JSON.stringify(data, null, 2));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  }

  return (
    <button
      type="button"
      onClick={handleCopy}
      className="min-h-[36px] border border-black/[0.15] bg-[#ffffff] px-3 text-[12px] font-mono font-medium text-[#101010] hover:bg-[#f7f7f7] focus:outline-none focus:ring-2 focus:ring-[#101010]"
    >
      {copied ? "Copied JSON" : "Copy analysis JSON"}
    </button>
  );
}
