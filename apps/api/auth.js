import { betterAuth } from "better-auth";
import { customSession, genericOAuth } from "better-auth/plugins";

/** @type {ReturnType<import("better-auth").betterAuth> | null} */
let auth = null;

/**
 * A claim may be missing, a single string or a list.
 * @param {unknown} value
 * @returns {string[]}
 */
const toList = (value) => [value ?? []].flat().filter(Boolean).map(String);

/**
 * The CMU directory fields stored on the user row, read from Keycloak claims.
 * @param {Record<string, any>} profile
 */
const mapProfileToUser = (profile) => ({
  // The Andrew ID. Do not derive it from the email: users may have alias emails.
  andrewId:     profile.preferred_username || "",
  firstName:    profile.given_name || "",
  lastName:     profile.family_name || "",
  class:        profile.class || "",
  affiliations: toList(profile.affiliations),
  colleges:     toList(profile.colleges),
  departments:  toList(profile.departments),
});

/**
 * Faculty and staff count as professors.
 * @param {unknown} affiliations
 */
const isProfessor = (affiliations) =>
  toList(affiliations).some((a) => ["faculty", "staff"].includes(a.toLowerCase()));

/**
 * Initialize the auth instance.
 * Must be called before getAuth() or mounting auth routes.
 * @param {import("pg").Pool} pool
 */
export function initAuth(pool) {
  const serverUrl = process.env.SERVER_URL || "http://localhost:5050";
  const clientUrl = process.env.BETTER_AUTH_URL || "http://localhost:3000";

  const clientId = process.env.AUTH_CLIENT_ID;
  const clientSecret = process.env.AUTH_CLIENT_SECRET;
  const issuer = process.env.AUTH_ISSUER;
  const secret = process.env.BETTER_AUTH_SECRET;

  if (!clientId || !clientSecret || !issuer || !secret) {
    throw new Error(
      "Missing required auth environment variables. Check AUTH_CLIENT_ID, AUTH_CLIENT_SECRET, AUTH_ISSUER, and BETTER_AUTH_SECRET in config.env."
    );
  }

  auth = betterAuth({
    baseURL: serverUrl,
    trustedOrigins: [clientUrl],
    secret,
    database: pool,

    user: {
      // Must match the columns of the "user" table. `input: false` stops users
      // from setting these through the auth API.
      additionalFields: {
        andrewId:     { type: "string",   required: false, defaultValue: "", input: false },
        firstName:    { type: "string",   required: false, defaultValue: "", input: false },
        lastName:     { type: "string",   required: false, defaultValue: "", input: false },
        class:        { type: "string",   required: false, defaultValue: "", input: false },
        affiliations: { type: "string[]", required: false, defaultValue: [], input: false },
        colleges:     { type: "string[]", required: false, defaultValue: [], input: false },
        departments:  { type: "string[]", required: false, defaultValue: [], input: false },
      },
    },

    plugins: [
      genericOAuth({
        config: [
          {
            providerId: "keycloak",
            clientId,
            clientSecret,
            discoveryUrl: `${issuer}/.well-known/openid-configuration`,
            redirectURI: `${serverUrl}/api/auth/oauth2/callback/keycloak`,
            scopes: ["openid", "email", "profile", "offline_access"],
            mapProfileToUser,
            // Refresh the directory fields on every sign-in, not only the first.
            overrideUserInfo: true,
          },
        ],
      }),
      // isProfessor is not stored; it is worked out from affiliations for each session.
      customSession(async ({ user, session }) => ({
        user: {
          ...user,
          isProfessor: isProfessor(/** @type {Record<string, unknown>} */ (user).affiliations),
        },
        session,
      })),
    ],
  });

  return auth;
}

export function getAuth() {
  if (!auth) throw new Error("Auth not initialized. Call initAuth(pool) first.");
  return auth;
}
