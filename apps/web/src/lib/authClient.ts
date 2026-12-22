import { createAuthClient } from "better-auth/react";
import { genericOAuthClient, inferAdditionalFields } from "better-auth/client/plugins";

// Auth requests go to the page's own origin. Under `npm run dev` the Vite
// /api/auth proxy rule forwards them to the API without stripping the prefix;
// in production the same path must be routed to the API.
export const authClient = createAuthClient({
  baseURL: window.location.origin,
  plugins: [
    genericOAuthClient(),
    // Mirrors the extra fields on session.user from apps/api/auth.js so they are typed:
    // user.additionalFields, plus isProfessor, which the server adds to each session.
    inferAdditionalFields({
      user: {
        andrewId: { type: "string", required: false },
        isProfessor: { type: "boolean", required: false },
        firstName: { type: "string", required: false },
        lastName: { type: "string", required: false },
        class: { type: "string", required: false },
        affiliations: { type: "string[]", required: false },
        colleges: { type: "string[]", required: false },
        departments: { type: "string[]", required: false },
      },
    }),
  ],
});

export const { signIn, signOut, useSession } = authClient;
