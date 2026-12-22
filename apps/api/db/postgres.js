import { fileURLToPath } from "node:url";
import process from "node:process";
import dotenv from "dotenv";
import pg from "pg";

// Resolve relative to this module so scripts work from any directory.
// Existing environment variables (including Railway secrets) take precedence.
dotenv.config({ path: fileURLToPath(new URL("../config.env", import.meta.url)) });

export function createPostgresPool() {
  if (!process.env.DATABASE_URL) {
    throw new Error("Set DATABASE_URL in apps/api/config.env or the process environment.");
  }

  return new pg.Pool({
    connectionString: process.env.DATABASE_URL,
    max: 10,
    connectionTimeoutMillis: 5000,
    idleTimeoutMillis: 30000,
  });
}

/** @type {import("pg").Pool | null} */
let pool = null;

/**
 * Create the server's one shared pool. Call once at startup, before any route runs.
 * Scripts that only need a short-lived connection use createPostgresPool() instead.
 */
export function initPool() {
  if (pool) throw new Error("PostgreSQL pool already initialized.");
  pool = createPostgresPool();
  pool.on("error", (err) => console.error("PostgreSQL pool error:", err));
  return pool;
}

/** The shared pool created by initPool(). */
export function getPool() {
  if (!pool) throw new Error("PostgreSQL pool not initialized. Call initPool() first.");
  return pool;
}
