import type { Metadata } from "next";
import Link from "next/link";
import { Logo } from "@/components/Logo";
import { LoginForm } from "@/components/portal/LoginForm";

export const metadata: Metadata = { title: "Entra a tu panel", robots: { index: false } };

export default function LoginPage() {
  return (
    <main className="entrar">
      <div>
        <Link href="/" className="inline-block" aria-label="CODEX AI Consulting, inicio"><Logo priority className="h-9 w-auto" /></Link>
        <h1 className="display mt-6 text-5xl">Entra a tu panel</h1>
        <div className="mt-6">
          <LoginForm />
        </div>
      </div>
    </main>
  );
}
