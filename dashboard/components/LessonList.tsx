import { EmptyState } from "@polaris-frame/ui";
import type { LessonItem } from "@/lib/api";

interface Props {
  lessons: LessonItem[];
}

export function LessonList({ lessons }: Props) {
  if (lessons.length === 0) {
    return (
      <EmptyState
        title="NO LESSONS YET"
        description="Weekly review lessons appear after Saturday 10:00 IST runs"
      />
    );
  }

  return (
    <div className="divide-y divide-black/[0.08] border border-black/[0.08]">
      {lessons.map((l, idx) => (
        <div key={l.id ?? idx} className="p-3.5 space-y-1">
          <div className="font-mono text-[11px] font-semibold text-[#616161]">
            Week of {l.week_start}
          </div>
          <p className="text-[13px] text-[#101010] leading-relaxed">{l.text}</p>
        </div>
      ))}
    </div>
  );
}
