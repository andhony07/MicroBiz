import React, { createContext, useContext, useEffect, useState } from "react";
import { apiRequest, clearTokens, getAccessToken, setTokens } from "../services/api";
import type { Store, TokenResponse, User } from "../types/api";

interface AuthContextValue {
  user: User | null;
  store: Store | null;
  loading: boolean;
  includeDemo: boolean;
  setIncludeDemo: (v: boolean) => void;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  refreshStore: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [store, setStore] = useState<Store | null>(null);
  const [loading, setLoading] = useState(true);
  const [includeDemo, setIncludeDemo] = useState(false);

  const loadSession = async () => {
    if (!getAccessToken()) {
      setLoading(false);
      return;
    }
    try {
      const me = await apiRequest<User>("/auth/me");
      setUser(me);
      try {
        const st = await apiRequest<Store>("/stores/current");
        setStore(st);
        setIncludeDemo(st.demo_mode_enabled);
      } catch {
        setStore(null);
      }
    } catch {
      clearTokens();
      setUser(null);
      setStore(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadSession();
  }, []);

  const login = async (email: string, password: string) => {
    const tokens = await apiRequest<TokenResponse>(
      "/auth/login",
      {
        method: "POST",
        body: JSON.stringify({ email, password }),
      },
      false
    );
    setTokens(tokens.access_token, tokens.refresh_token);
    await loadSession();
  };

  const logout = async () => {
    try {
      await apiRequest("/auth/logout", { method: "POST" });
    } catch {
      // ignore
    }
    clearTokens();
    setUser(null);
    setStore(null);
  };

  const refreshStore = async () => {
    try {
      const st = await apiRequest<Store>("/stores/current");
      setStore(st);
    } catch {
      setStore(null);
    }
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        store,
        loading,
        includeDemo,
        setIncludeDemo,
        login,
        logout,
        refreshStore,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
