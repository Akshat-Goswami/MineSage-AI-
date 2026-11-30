"use client";
import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/components/providers";
export default function Home() { const { user, ready } = useAuth(); const router = useRouter(); useEffect(() => { if (ready) router.replace(user ? "/overview" : "/login"); }, [ready, user, router]); return <div className="min-h-screen grid place-items-center muted">Opening MineSage AI…</div>; }
