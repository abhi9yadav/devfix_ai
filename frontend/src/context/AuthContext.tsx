import React, { createContext, useContext, useEffect, useState, useCallback } from "react";
import { QueryClientContext } from "@tanstack/react-query";
import { onAuthStateChanged, type User as FirebaseUser } from "firebase/auth";
import { auth, signOutUser } from "@/lib/firebase";
import { apiRequest } from "@/services/api";
import type { User } from "@/types/api";

interface AuthContextValue {
  firebaseUser: FirebaseUser | null;
  user: User | null;
  loading: boolean;
  error: string | null;
  theme: "dark" | "light";
  setTheme: (theme: "dark" | "light") => void;
  refreshUser: () => Promise<void>;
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

  const logout = useCallback(async () => {
    await signOutUser();
    setUser(null);
    setFirebaseUser(null);
    queryClient?.clear();
  }, [queryClient]);

  return (
    <AuthContext.Provider
      value={{
        firebaseUser,
        user,
        loading,
        error,
        theme,
        setTheme: applyTheme,
        refreshUser: fetchBackendUser,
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
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
