import { NextRequest, NextResponse } from "next/server";
import { getLogSessionDetail } from "@/lib/supabase-data";

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest) {
  const key = request.nextUrl.searchParams.get("key") ?? "";
  if (!key) {
    return NextResponse.json({ error: "Missing key parameter" }, { status: 400 });
  }
  try {
    const data = await getLogSessionDetail(key);
    return NextResponse.json(data);
  } catch (err) {
    return NextResponse.json(
      { error: err instanceof Error ? err.message : "Failed to load log session" },
      { status: 500 }
    );
  }
}
