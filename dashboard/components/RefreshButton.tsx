"use client";

import { useRouter } from "next/navigation";
import { RefreshCw } from "lucide-react";
import { useState } from "react";
import { Button } from "@polaris-frame/ui";

export function RefreshButton() {
  const router = useRouter();
  const [spinning, setSpinning] = useState(false);

  const handleRefresh = () => {
    setSpinning(true);
    router.refresh();
    setTimeout(() => setSpinning(false), 1000);
  };

  return (
    <Button variant="secondary" size="sm" onClick={handleRefresh}>
      <RefreshCw size={13} className={spinning ? "animate-spin" : ""} />
      Refresh
    </Button>
  );
}
