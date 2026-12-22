import express from "express";
import cors from "cors";
import { toNodeHandler } from "better-auth/node";
import opportunities from "./routes/opportunities.js";
import catalog from "./routes/catalog.js";
import professors from "./routes/professors.js";
import users from "./routes/users.js";
import { connectToDatabase } from "./db/connection.js";
import { initPool } from "./db/postgres.js";
import { initAuth } from "./auth.js";

const PORT = process.env.PORT || 5050;
const app = express();

// Credentials-aware CORS — required for better-auth cookie sessions.
const corsOptions = {
  origin: process.env.BETTER_AUTH_URL || "http://localhost:3000",
  credentials: true,
};
app.use(cors(corsOptions));
// Explicitly handle OPTIONS preflight for all routes (required for
// cross-origin POST/PATCH/DELETE with credentials or custom headers).
app.options("/*splat", cors(corsOptions));

async function startServer() {
  try {
    // One PostgreSQL pool, shared by auth and the routes (routes read it with getPool()).
    // Routes not yet moved off MongoDB still need connectToDatabase() below.
    const pool = initPool();
    // Fail at startup, not on the first request, if PostgreSQL is unreachable.
    await pool.query("SELECT 1");
    const auth = initAuth(pool);
    await connectToDatabase();

    // Auth routes MUST be mounted before express.json().
    // Express v5 uses /*splat instead of /* for wildcard routes.
    app.all("/api/auth/*splat", toNodeHandler(auth));

    app.use(express.json());
    app.use("/opportunities", opportunities);
    app.use("/catalog", catalog);
    app.use("/professors", professors);
    app.use("/users", users);

    app.listen(PORT, () => {
      console.log(`Server listening on port ${PORT}`);
    });
  } catch (err) {
    console.error("Failed to start server:", err);
    process.exit(1);
  }
}

startServer();
