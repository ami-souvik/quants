import { NextRequest, NextResponse } from "next/server";
import { getDailyReport } from "@/lib/supabase-data";

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest) {
  const date =
    request.nextUrl.searchParams.get("date") ??
    new Date().toISOString().split("T")[0];
  try {
    const data = await getDailyReport(date);
    if (!data) {
      return NextResponse.json(
        { error: `No report found for ${date}` },
        { status: 404 }
      );
    }
    return NextResponse.json(data);
  } catch (err) {
    return NextResponse.json(
      { error: err instanceof Error ? err.message : "Failed to load report" },
      { status: 500 }
    );
  }
}
