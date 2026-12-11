import React, { createContext, useContext, useEffect, useState, useCallback } from "react";
import { QueryClientContext } from "@tanstack/react-query";
import { onAuthStateChanged, type User as FirebaseUser } from "firebase/auth";
import {
  auth,
  signInAsDemo,
  signOutUser,
  upgradeDemoWithProvider,
} from "@/lib/firebase";
import { apiRequest } from "@/services/api";
import { demoService } from "@/services/demoService";
import type { DemoSessionStatus, User } from "@/types/api";

interface AuthContextValue {
  firebaseUser: FirebaseUser | null;
  user: User | null;
  isDemoUser: boolean;
  loading: boolean;
  error: string | null;
  theme: "dark" | "light";
  setTheme: (theme: "dark" | "light") => void;
  refreshUser: () => Promise<void>;
  startDemoSession: () => Promise<DemoSessionStatus>;
  upgradeDemoAccount: (provider: "google" | "github") => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const queryClient = useContext(QueryClientContext);
  const [firebaseUser, setFirebaseUser] = useState<FirebaseUser | null>(null);
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [theme, setThemeState] = useState<"dark" | "light">(() => {
    const saved = localStorage.getItem("devfix-theme");
    return saved === "light" ? "light" : "dark";
  });

  const applyTheme = useCallback((next: "dark" | "light") => {
    setThemeState(next);
    localStorage.setItem("devfix-theme", next);
    const root = document.documentElement;
    if (next === "dark") {
      root.classList.add("dark");
    } else {
      root.classList.remove("dark");
    }
  }, []);

  useEffect(() => {
    applyTheme(theme);
  }, [applyTheme, theme]);

  const fetchBackendUser = useCallback(async () => {
    try {
      setError(null);
      const profile = await apiRequest<User>("/users/me");
      setUser(profile);
      if (profile.preferences?.theme) {
        applyTheme(profile.preferences.theme);
      }
      if (profile.user_type === "demo") {
        // Ensure isolated demo repository & TTL session always exist after refresh
        await demoService.initialize().catch(() => null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load user profile");
    }
  }, [applyTheme]);

  useEffect(() => {
    if (!auth) {
      setLoading(false);
      return;
    }
    const unsub = onAuthStateChanged(auth, async (fbUser) => {
      setFirebaseUser(fbUser);
      if (fbUser) {
        await fetchBackendUser();
      } else {
        setUser(null);
      }
      setLoading(false);
    });
    return () => unsub();
  }, [fetchBackendUser]);

  const startDemoSession = useCallback(async () => {
    setError(null);
    await signInAsDemo();
    const demoStatus = await demoService.initialize();
    await fetchBackendUser();
    queryClient?.invalidateQueries();
    return demoStatus;
  }, [fetchBackendUser, queryClient]);

  const upgradeDemoAccount = useCallback(
    async (provider: "google" | "github") => {
      setError(null);
      await upgradeDemoWithProvider(provider);
      await auth?.currentUser?.getIdToken(true);
      await fetchBackendUser();
      queryClient?.invalidateQueries();
    },
    [fetchBackendUser, queryClient]
  );

  const logout = useCallback(async () => {
    await signOutUser();
    setUser(null);
    setFirebaseUser(null);
    queryClient?.clear();
  }, [queryClient]);

  const isDemoUser = Boolean(user?.user_type === "demo" || firebaseUser?.isAnonymous);

  return (
    <AuthContext.Provider
      value={{
        firebaseUser,
        user,
        isDemoUser,
        loading,
        error,
        theme,
        setTheme: applyTheme,
        refreshUser: fetchBackendUser,
        startDemoSession,
        upgradeDemoAccount,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within AuthProvider");
  }
  return ctx;
}
