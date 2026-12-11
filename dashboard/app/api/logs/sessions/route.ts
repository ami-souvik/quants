import { NextRequest, NextResponse } from "next/server";
import { getLogSessions } from "@/lib/supabase-data";

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest) {
  const date =
    request.nextUrl.searchParams.get("date") ??
    new Date().toISOString().split("T")[0];
  try {
    const data = await getLogSessions(date);
    return NextResponse.json(data);
  } catch (err) {
    return NextResponse.json(
      { error: err instanceof Error ? err.message : "Failed to load log sessions" },
      { status: 500 }
    );
  }
}
