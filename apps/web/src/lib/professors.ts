import { ProfessorType } from "../DataTypes";
import { getDevMockProfessor } from "../data/devMockProfessors";
import { isDevBypass } from "./devBypass";

const listOf = (value: unknown): string[] => (Array.isArray(value) ? value : value ? [String(value)] : []);

/** A professor from GET /professors/:id in the shape the UI renders. The API has no profile picture yet. */
const toProfessor = (data: any): ProfessorType => ({
  _id: data.id,
  name: data.name ?? "",
  department: listOf(data.departments),
  college: listOf(data.colleges),
  email: data.email ?? "",
  bio: data.bio ?? undefined,
  media: data.media ?? [],
  positions: data.positions ?? [],
  tags: data.tags ?? [],
});

/** Looks a professor up by Andrew ID, email or id. Resolves null when there is no such professor. */
export async function fetchProfessor(id: string): Promise<ProfessorType | null> {
  try {
    const res = await fetch(`/api/professors/${encodeURIComponent(id.trim())}`);
    if (res.ok) return toProfessor(await res.json());
    if (res.status !== 404) throw new Error(res.statusText);
  } catch (err) {
    if (!isDevBypass) throw err;
  }
  return getDevMockProfessor(id);
}
