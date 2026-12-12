import { Card, PageHeader } from "@polaris-frame/ui";
import { ProfileForm } from "@/components/ProfileForm";
import { getProfile } from "@/lib/supabase-data";

export const dynamic = "force-dynamic";
export const revalidate = 60;

export default async function ProfilePage() {
  let profile = null;
  let error: string | null = null;
  try {
    profile = await getProfile();
  } catch (err) {
    error = err instanceof Error ? err.message : "Database offline";
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title="Investor Profile"
        badge={{ label: "PAPER RULES", tone: "info" }}
        subtitle="Configure horizon, risk per trade, max positions, and autopilot switch"
      />
      {error || !profile ? (
        <Card title="API Offline">
          <p className="text-[13px] text-bear font-mono">{error ?? "Unable to load profile"}</p>
        </Card>
      ) : (
        <ProfileForm initial={profile} />
      )}
    </div>
  );
}
