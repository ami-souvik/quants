"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { StatusChip } from "@/components/StatusChip";
import type { RuleProposalItem } from "@/lib/api";

interface Props {
  proposal: RuleProposalItem;
}

export function ProposalCard({ proposal }: Props) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function decide(decision: "APPROVE" | "REJECT") {
    setBusy(true);
    setError(null);
    try {
      const res = await fetch(`/api/review/proposals/${proposal.id}/decision`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ decision }),
      });
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        throw new Error(data.error || `HTTP ${res.status}`);
      }
      router.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update proposal");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="border border-black/[0.08] bg-[#ffffff] p-4 space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="font-mono text-[13px] font-semibold text-[#101010]">
          {proposal.key}: <span className="text-[#616161]">{proposal.current_value}</span> →{" "}
          <span>{proposal.proposed_value}</span>
        </div>
        <StatusChip status={proposal.status} />
      </div>
      <p className="text-[13px] text-[#616161]">{proposal.rationale}</p>
      {error && <p className="text-[12px] text-bear font-mono">{error}</p>}
      {proposal.status === "PENDING" && (
        <div className="flex gap-2 pt-1">
          <button
            type="button"
            disabled={busy}
            onClick={() => decide("APPROVE")}
            className="min-h-[44px] border border-[#101010] bg-[#101010] px-4 text-[13px] font-medium text-[#ffffff] hover:opacity-90 disabled:opacity-50 focus:outline-none focus:ring-2 focus:ring-[#101010]"
          >
            Approve override
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => decide("REJECT")}
            className="min-h-[44px] border border-black/[0.15] bg-[#ffffff] px-4 text-[13px] font-medium text-[#101010] hover:bg-[#f7f7f7] disabled:opacity-50 focus:outline-none focus:ring-2 focus:ring-[#101010]"
          >
            Reject
          </button>
        </div>
      )}
    </div>
  );
}
