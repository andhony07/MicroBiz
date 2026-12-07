import React, { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useNavigate } from "react-router-dom";
import { LockKeyhole, ShieldCheck } from "lucide-react";
import { useAuth } from "../../hooks/useAuth";
import { Button, Card, Input } from "../../components/ui/Primitives";

const loginSchema = z.object({
  email: z.string().email("Enter a valid email address"),
  password: z.string().min(8, "Password must be at least 8 characters"),
});

type LoginForm = z.infer<typeof loginSchema>;

export function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [serverError, setServerError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<LoginForm>({
    resolver: zodResolver(loginSchema),
  });

  const onSubmit = async (data: LoginForm) => {
    setServerError(null);
    try {
      await login(data.email, data.password);
      navigate("/");
    } catch (err) {
      setServerError(err instanceof Error ? err.message : "Authentication failed");
    }
  };

  return (
    <div className="flex min-h-[100dvh] items-center justify-center bg-slate-50 p-4 dark:bg-[#0B1120]">
      <div className="grid w-full max-w-4xl grid-cols-1 overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xl dark:border-slate-800 dark:bg-slate-900 md:grid-cols-2">
        <div className="flex flex-col justify-between bg-slate-950 p-8 text-white">
          <div>
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-sky-500 font-bold text-white">
                P
              </div>
              <span className="text-xl font-bold tracking-tight">PayTrack</span>
            </div>
            <h2 className="mt-8 text-2xl font-bold leading-snug tracking-tight">
              Direct UPI acceptance, statement reconciliation, and verified store intelligence.
            </h2>
            <p className="mt-3 text-sm leading-relaxed text-slate-400">
              Built for Indian retail stores. Zero wallet custody, zero unauthorized scraping, and strict separation between unverified detections and confirmed bank revenue.
            </p>
          </div>
          <div className="mt-8 flex items-center gap-2 text-xs text-slate-400">
            <ShieldCheck className="h-4 w-4 text-emerald-400" />
            <span>Audit-logged · Asia/Kolkata (IST) · Decimal INR Precision</span>
          </div>
        </div>

        <div className="p-8">
          <div className="flex items-center gap-2 text-slate-900 dark:text-slate-100">
            <LockKeyhole className="h-5 w-5 text-sky-500" />
            <h1 className="text-xl font-bold">Owner Sign In</h1>
          </div>
          <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
            Sign in to manage QR codes, transactions, and reconciliation.
          </p>

          <form onSubmit={handleSubmit(onSubmit)} className="mt-6 space-y-4">
            {serverError && (
              <div
                role="alert"
                className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-sm text-rose-600 dark:text-rose-400"
              >
                {serverError}
              </div>
            )}

            <div className="space-y-1.5">
              <label htmlFor="email" className="block text-sm font-medium text-slate-700 dark:text-slate-300">
                Email Address
              </label>
              <Input
                id="email"
                type="email"
                placeholder="owner@paytrack.in"
                {...register("email")}
              />
              {errors.email && (
                <p className="text-xs text-rose-500">{errors.email.message}</p>
              )}
            </div>

            <div className="space-y-1.5">
              <label htmlFor="password" className="block text-sm font-medium text-slate-700 dark:text-slate-300">
                Password
              </label>
              <Input
                id="password"
                type="password"
                placeholder="••••••••••••"
                {...register("password")}
              />
              {errors.password && (
                <p className="text-xs text-rose-500">{errors.password.message}</p>
              )}
            </div>

            <Button type="submit" className="w-full" disabled={isSubmitting}>
              {isSubmitting ? "Signing in..." : "Sign in to PayTrack"}
            </Button>
          </form>
        </div>
      </div>
    </div>
  );
}
