"use client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createContext, useContext, useEffect, useState } from "react";
import type { User } from "@/lib/types";
import { getMe, hasAccessToken, logout, refreshSession, setAccessToken } from "@/lib/api";

type Auth = { user: User | null; ready: boolean; accept: (u: User) => void; signOut: () => Promise<void> };
const AuthContext = createContext<Auth>({ user: null, ready: false, accept: () => {}, signOut: async () => {} });
const client = new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } } });
export const useAuth = () => useContext(AuthContext);
export function Providers({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);
  useEffect(() => { let live = true; (async () => { const ok = await refreshSession(); if (ok) { try { const me = await getMe(); if (live) setUser(me); } catch { setAccessToken(null); } } if (live) setReady(true); })(); return () => { live = false; }; }, []);
  const signOut = async () => { await logout(); setUser(null); };
  return <QueryClientProvider client={client}><AuthContext.Provider value={{ user, ready, accept: setUser, signOut }}>{children}</AuthContext.Provider></QueryClientProvider>;
}
