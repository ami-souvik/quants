"use client";

import { usePathname, useRouter } from "next/navigation";
import { Input } from "@polaris-frame/ui";

interface Props {
  selectedDate: string;
}

export function DecisionsDatePicker({ selectedDate }: Props) {
  const router = useRouter();
  const pathname = usePathname();

  return (
    <Input
      type="date"
      defaultValue={selectedDate}
      max={new Date().toISOString().split("T")[0]}
      className="w-auto"
      onChange={(e) => {
        const d = e.target.value;
        if (d) router.push(`${pathname}?date=${d}`);
      }}
    />
  );
}
