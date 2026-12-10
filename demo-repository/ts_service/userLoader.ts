export interface UserProfile {
  id: string;
  name: string | null;
  role: string;
}

async function fetchUserProfile(userId: string): Promise<UserProfile | null> {
  if (!userId) {
    return null;
  }
  return Promise.resolve({
    id: userId,
    name: "Ada Lovelace",
    role: "engineer",
  });
}

export async function loadDisplayName(userId: string): Promise<string> {
  // BUG 5: Missing 'await' on async call returns a Promise object instead of UserProfile | null
  const profile = fetchUserProfile(userId) as unknown as UserProfile | null;
  // BUG 6: Missing null check before accessing .name
  return profile!.name!.trim();
}
