"use client";

// Who is logged in, shared by every page inside the app (React context).
//
// On load: GET /auth/me (api.ts refreshes the token if needed).
//   ok  -> show the app with the user
//   401 -> go to /login?next=<this page>, so after login we come back here

import { useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useState } from "react";

import { getMe, logout as apiLogout, type User } from "./api";

type Auth = { user: User; signOut: () => Promise<void> };

const AuthContext = createContext<Auth | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const router = useRouter();

  useEffect(() => {
    // once, when the app opens (not on every page change)
    let alive = true;
    const here = window.location.pathname;
    getMe()
      .then((u) => alive && setUser(u))
      .catch(() => alive && router.replace(`/login?next=${encodeURIComponent(here)}`));
    return () => {
      alive = false;
    };
  }, [router]);

  const signOut = useCallback(async () => {
    await apiLogout().catch(() => undefined); // even if it fails, leave the app
    // full page load (not router.push): Next.js keeps visited pages in memory, a reload
    // makes sure nothing of this user stays on screen for the next one
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- on purpose
    window.location.assign("/login");
  }, []);

  if (!user) return <FullPageLoader />;
  return <AuthContext.Provider value={{ user, signOut }}>{children}</AuthContext.Provider>;
}

export function useAuth(): Auth {
  const auth = useContext(AuthContext);
  if (!auth) throw new Error("useAuth must be used inside <AuthProvider>");
  return auth;
}

function FullPageLoader() {
  return (
    <div className="grid min-h-dvh place-items-center" aria-busy="true">
      <span className="h-5 w-5 animate-spin rounded-full border-2 border-line border-t-brand" />
    </div>
  );
}
