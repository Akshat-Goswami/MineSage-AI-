"use client";
import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/components/providers";
export function AuthGuard({ children }: { children: React.ReactNode }) { const { user, ready } = useAuth(); const router = useRouter(); useEffect(() => { if (ready && !user) router.replace("/login"); }, [ready, user, router]); if (!ready || !user) return <div className="min-h-screen grid place-items-center muted">Loading your workspace…</div>; return <>{children}</>; }
