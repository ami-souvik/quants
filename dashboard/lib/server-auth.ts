import { NextRequest, NextResponse } from "next/server";
import { auth } from "@/lib/auth";

export const INSTANCE_ID = process.env.INSTANCE_ID ?? "main";

/**
 * Verify Better Auth session on write routes when auth is configured.
 * If DATABASE_URL is not set or auth throws in local dev without login,
 * only enforce when BETTER_AUTH_SECRET is explicitly set in production.
 */
export async function requireSession(
  request: NextRequest
): Promise<NextResponse | null> {
  const isVercelProd = process.env.VERCEL_ENV === "production";
  if (isVercelProd && !process.env.BETTER_AUTH_SECRET) {
    return NextResponse.json(
      { error: "Server misconfigured: BETTER_AUTH_SECRET is required in production" },
      { status: 500 }
    );
  }
  if (isVercelProd || (process.env.NODE_ENV === "production" && process.env.BETTER_AUTH_SECRET)) {
    try {
      const session = await auth.api.getSession({ headers: request.headers });
      if (!session?.user) {
        return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
      }
    } catch {
      return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
    }
  }
  return null;
}
