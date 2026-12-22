export interface StudentProfile {
  name: string;
  email: string;
  image?: string;
  major: string;
  class: string;
  colleges: string[];
  departments: string[];
}

// Dev-only sample student for UI preview when the backend is unreachable.
const DEV_MOCK_PROFILE: StudentProfile = {
  name: "Jordan Lee",
  email: "jlee2@andrew.cmu.edu",
  major: "Information Systems",
  class: "Junior",
  colleges: ["Dietrich College of Humanities and Social Sciences"],
  departments: ["Information Systems"],
};

export default DEV_MOCK_PROFILE;
