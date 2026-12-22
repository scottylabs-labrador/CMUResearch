import { useEffect, useState } from "react";
import ProfileHeader from "../components/profile/ProfileHeader";
import ProfilePageShell from "../components/profile/ProfilePageShell";
import ProfileDetails from "../components/profile/ProfileDetails";
import AboutSection from "../components/profile/AboutSection";
import Alert from "../components/ui/Alert";
import { useSession } from "../lib/authClient";
import { isDevBypass } from "../lib/devBypass";
import { toArray } from "../utils";
import DEV_MOCK_PROFILE, { StudentProfile } from "../data/devMockProfile";

type EditableFields = Partial<Pick<StudentProfile, "major">>;

const emptyProfile: StudentProfile = {
  name: "",
  email: "",
  major: "",
  class: "",
  colleges: [],
  departments: [],
};

const ProfilePage = () => {
  const { data: session, isPending } = useSession();
  const userId = session?.user?.id;
  const [profile, setProfile] = useState<StudentProfile>(emptyProfile);
  const [loadFailed, setLoadFailed] = useState(false);
  const [saveFailed, setSaveFailed] = useState(false);

  useEffect(() => {
    if (!session?.user) {
      if (isDevBypass && !isPending) setProfile(DEV_MOCK_PROFILE);
      return;
    }
    setProfile((prev) => ({
      ...prev,
      name: session.user.name ?? "",
      email: session.user.email ?? "",
      image: session.user.image ?? undefined,
      class: session.user.class ?? prev.class,
    }));
  }, [session, isPending]);

  useEffect(() => {
    if (!userId) return;

    const fetchProfile = async () => {
      try {
        const res = await fetch(`/api/users/${userId}`, { credentials: "include" });
        if (!res.ok) throw new Error(res.statusText);

        const data = await res.json();
        setLoadFailed(false);
        setProfile((prev) => ({
          ...prev,
          class: data.class ?? prev.class,
          major: data.major ?? "",
          colleges: toArray(data.colleges),
          departments: toArray(data.departments),
        }));
      } catch (err) {
        console.error("Error fetching profile", err);
        setLoadFailed(true);
      }
    };

    fetchProfile();
  }, [userId]);

  const saveProfile = async (updates: EditableFields) => {
    const previous = Object.fromEntries(
      Object.keys(updates).map((key) => [key, profile[key as keyof EditableFields]])
    ) as EditableFields;
    setProfile((prev) => ({ ...prev, ...updates }));
    setSaveFailed(false);
    if (!userId) return;
    try {
      const res = await fetch(`/api/users/${userId}`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(updates),
      });
      if (!res.ok) throw new Error(res.statusText);
    } catch (err) {
      console.error("Error saving profile", err);
      setProfile((prev) => ({ ...prev, ...previous }));
      setSaveFailed(true);
    }
  };

  return (
    <ProfilePageShell breadcrumbCurrent="About you">
      <ProfileHeader
        profileImage={profile.image}
        name={profile.name}
        major={profile.major}
        class={profile.class}
        email={profile.email}
      />

      {saveFailed || loadFailed ? (
        <Alert className="mt-6">
          {saveFailed
            ? "Couldn’t save your last change, so it was undone. Check your connection and try again."
            : "Couldn’t load your saved profile. Refresh the page before making changes."}
        </Alert>
      ) : null}

      <AboutSection title="Details" className="mt-8">
        <ProfileDetails
          major={profile.major}
          class={profile.class}
          colleges={profile.colleges}
          email={profile.email}
          onMajorChange={(major) => saveProfile({ major })}
        />
      </AboutSection>
    </ProfilePageShell>
  );
};

export default ProfilePage;
