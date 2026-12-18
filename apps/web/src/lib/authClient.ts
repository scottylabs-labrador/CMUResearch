import { createAuthClient } from "better-auth/react";
import { genericOAuthClient, inferAdditionalFields } from "better-auth/client/plugins";

// baseURL points to the Vite dev server; the /api/auth proxy rule forwards
// requests to the backend without stripping the prefix.
export const authClient = createAuthClient({
  baseURL: "http://localhost:3000",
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
