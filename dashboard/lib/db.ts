import { Pool } from "pg";

const globalForPg = globalThis as unknown as { pgPool?: Pool };

export function getPool(): Pool {
  if (!globalForPg.pgPool) {
    const connectionString =
      process.env.DATABASE_URL || process.env.POSTGRES_URL;
    globalForPg.pgPool = new Pool(
      connectionString
        ? { connectionString, max: 5, idleTimeoutMillis: 30_000 }
        : { max: 5, idleTimeoutMillis: 30_000 }
    );
  }
  return globalForPg.pgPool;
}

export function assertDatabaseUrl(): void {
  if (!process.env.DATABASE_URL && !process.env.POSTGRES_URL) {
    throw new Error("DATABASE_URL is not configured");
  }
}
