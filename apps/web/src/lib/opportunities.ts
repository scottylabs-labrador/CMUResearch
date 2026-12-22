import { ResearchType } from "../DataTypes";
import { ResearchOpportunity } from "../types/ResearchOpportunity";
import DEV_MOCK_RESEARCHES from "../data/devMockResearches";
import { isDevBypass } from "./devBypass";

export const OPPORTUNITIES_URL = "/api/opportunities";

const PAY_LABELS: Record<string, string> = { paid: "Paid", unpaid: "Unpaid", credit: "Credit" };

/** A date as M/D/YY, e.g. 4/18/26. */
const shortDate = (iso: string) => {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? "" : `${date.getMonth() + 1}/${date.getDate()}/${String(date.getFullYear()).slice(-2)}`;
};

/** A listing from GET /opportunities in the shape the UI renders. */
export const toResearch = (item: any): ResearchType => ({
  _id: item.id,
  projectTitle: item.project_title ?? "",
  // Owners, as name → email. An owner without an email is shown by name only.
  contact: Object.fromEntries(((item.contacts ?? []) as { name: string; email: string | null }[]).map((c) => [c.name, c.email ?? ""])),
  department: item.departments ?? [],
  description: item.description ?? "",
  desiredSkillLevel: item.desired_skill_level ?? undefined,
  paidUnpaid: PAY_LABELS[item.pay_type],
  position: item.position ?? undefined,
  prereqs: item.prereqs ?? [],
  relevantLinks: item.relevant_links ?? [],
  source: item.source ?? undefined,
  timeAdded: item.created_at ? shortDate(item.created_at) : undefined,
  createdAt: item.created_at ?? undefined,
  timeCommitment: item.time_commitment ?? undefined,
  anticipatedEndDate: item.anticipated_end_date ?? undefined,
  keywords: item.keywords ?? [],
  college: item.colleges ?? [],
});

/** Contacts map a name to an Andrew ID, or to a full email for listings posted from the app. */
export const contactEmail = (value: string) => (value.includes("@") ? value : `${value}@andrew.cmu.edu`);

const contactAndrewId = (value: string) => (value.split("@")[0] ?? "").trim().toLowerCase();

export const isListedBy = (research: ResearchType, andrewId: string) =>
  Object.values(research.contact ?? {}).some((value) => contactAndrewId(String(value)) === contactAndrewId(andrewId));

/** Every listing; in the local design preview without a backend, the mock listings. */
export async function fetchOpportunities(): Promise<ResearchType[]> {
  try {
    const res = await fetch(`${OPPORTUNITIES_URL}/`);
    if (!res.ok) throw new Error(res.statusText);
    const data: any[] = await res.json();
    return data.map(toResearch);
  } catch (err) {
    if (isDevBypass) return DEV_MOCK_RESEARCHES;
    throw err;
  }
}

/** A professor's listings: those with a contact whose email has this Andrew ID before the @. */
export const listingsBy = (opportunities: ResearchType[], andrewId: string) =>
  opportunities.filter((research) => isListedBy(research, andrewId));

const topicsOf = (research: ResearchType) => [...research.department, ...(research.keywords ?? [])].map((topic) => topic.toLowerCase());

/** Other listings that share a department or keyword with this one, the most shared first. */
export function relatedTo(research: ResearchType, opportunities: ResearchType[], limit = 3): ResearchType[] {
  const topics = new Set(topicsOf(research));
  return opportunities
    .filter((other) => other._id !== research._id)
    .map((other) => ({ other, shared: topicsOf(other).filter((topic) => topics.has(topic)).length }))
    .filter(({ shared }) => shared > 0)
    .sort((a, b) => b.shared - a.shared)
    .slice(0, limit)
    .map(({ other }) => other);
}

/** The form's values in the shape POST /opportunities takes. */
const toRequestBody = (o: ResearchOpportunity) => ({
  project_title: o.projectTitle,
  description: o.description,
  desired_skill_level: o.desiredSkillLevel,
  pay_type: o.paidUnpaid ? o.paidUnpaid.toLowerCase() : "unknown",
  position: o.position,
  prereqs: o.prereqs,
  relevant_links: o.relevantLinks,
  time_commitment: o.timeCommitment,
  anticipated_end_date: o.anticipatedEndDate,
  keywords: o.keywords,
  colleges: o.colleges,
  departments: o.department,
  contacts: Object.entries(o.contact).map(([name, email]) => ({ name, email })),
});

export async function createOpportunity(opportunity: ResearchOpportunity): Promise<void> {
  const res = await fetch(OPPORTUNITIES_URL, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify(toRequestBody(opportunity)),
  });
  if (!res.ok) throw new Error(await res.text());
}

export async function deleteOpportunity(id: string): Promise<void> {
  const res = await fetch(`${OPPORTUNITIES_URL}/${encodeURIComponent(id)}`, {
    method: "DELETE",
    credentials: "include",
  });
  if (!res.ok) throw new Error(await res.text());
}
