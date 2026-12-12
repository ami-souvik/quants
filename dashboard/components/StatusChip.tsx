import { Badge } from "@polaris-frame/ui";

type Tone = "success" | "info" | "warning" | "critical" | "neutral";

interface Props {
  status: string;
  detail?: string;
}

export function StatusChip({ status, detail }: Props) {
  const norm = status.toUpperCase();
  let tone: Tone = "neutral";
  if (norm === "TAKEN" || norm === "TARGET HIT" || norm === "TARGET_HIT" || norm === "APPROVED") {
    tone = "success";
  } else if (norm === "QUEUED" || norm === "QUEUED FOR OPEN" || norm === "OPEN") {
    tone = "info";
  } else if (norm.startsWith("SKIPPED") || norm === "PENDING") {
    tone = "warning";
  } else if (norm.startsWith("EXPIRED") || norm === "STOP HIT" || norm === "STOP_HIT" || norm === "REJECTED") {
    tone = "critical";
  }

  const label = detail ? `${status.replace(/_/g, " ")} · ${detail}` : status.replace(/_/g, " ");
  return <Badge tone={tone}>{label}</Badge>;
}
