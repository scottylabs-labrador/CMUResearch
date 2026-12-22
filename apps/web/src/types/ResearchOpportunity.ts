/** The values of the form professors post a listing with. */
export interface ResearchOpportunity {
  projectTitle: string;
  /** Name → email. The poster is added as an owner whether or not they're listed. */
  contact: Record<string, string>;
  department: string[];
  description: string;
  desiredSkillLevel: string;
  paidUnpaid: string;
  position: string;
  prereqs: string[];
  relevantLinks: string[];
  timeCommitment: string;
  anticipatedEndDate: string;
  keywords: string[];
  colleges: string[];
}
