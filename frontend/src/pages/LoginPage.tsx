import React, { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { AlertCircle, Bot, Github, Loader2, ShieldCheck, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  isFirebaseConfigured,
  signInWithGithub,
  signInWithGoogle,
} from "@/lib/firebase";
import { useAuth } from "@/context/AuthContext";

export function LoginPage() {
  const { firebaseUser, loading, startDemoSession } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [submitting, setSubmitting] = useState<"google" | "github" | "demo" | null>(null);
  const [error, setError] = useState<string | null>(null);

  const from =
    (location.state as { from?: { pathname?: string } })?.from?.pathname || "/app/dashboard";

  useEffect(() => {
    if (!loading && firebaseUser) {
      navigate(from, { replace: true });
    }
  }, [firebaseUser, loading, navigate, from]);

  const handleSignIn = async (provider: "google" | "github" | "demo") => {
    setError(null);
    setSubmitting(provider);
    try {
      if (provider === "demo") {
        await startDemoSession();
        navigate("/app/dashboard", { replace: true });
        return;
      }
      if (provider === "google") {
        await signInWithGoogle();
      } else {
        await signInWithGithub();
      }
      navigate(from, { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setSubmitting(null);
    }
  };

  return (
    <div className="flex min-h-[calc(100vh-11rem)] flex-col items-center justify-center px-4 py-12">
      <Link to="/" className="mb-6 flex items-center gap-2.5">
        <div className="flex h-8 w-8 items-center justify-center rounded-md bg-primary text-primary-foreground">
          <Bot className="h-4 w-4" />
        </div>
        <span className="text-base font-semibold tracking-tight">DevFix AI</span>
      </Link>

      <Card className="w-full max-w-md border-subtle bg-panel">
        <CardHeader className="space-y-1.5 text-center">
          <CardTitle className="text-xl">Sign in to DevFix AI</CardTitle>
          <CardDescription>
            Authenticate to connect repositories, run multi-agent scans, and review Pull Requests.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {!isFirebaseConfigured && (
            <div className="flex items-start gap-2 rounded-md border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-status-warning">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>Firebase client variables (`VITE_FIREBASE_*`) are not configured.</span>
            </div>
          )}

          {error && (
            <div className="flex items-start gap-2 rounded-md border border-red-500/30 bg-red-500/10 p-3 text-xs text-status-error">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          <Button
            className="w-full"
            disabled={submitting !== null || !isFirebaseConfigured}
            onClick={() => handleSignIn("google")}
          >
            {submitting === "google" ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <svg className="h-4 w-4" viewBox="0 0 24 24" aria-hidden="true">
                <path
                  fill="currentColor"
                  d="M21.35 11.1h-9.17v2.73h6.51c-.33 3.81-3.5 5.44-6.5 5.44C8.36 19.27 5 16.25 5 12c0-4.1 3.2-7.27 7.2-7.27 3.09 0 4.9 1.97 4.9 1.97L19 4.72S16.56 2 12.1 2C6.42 2 2.03 6.8 2.03 12c0 5.05 4.13 10 10.22 10 5.35 0 9.25-3.67 9.25-9.09 0-1.15-.15-1.81-.15-1.81Z"
                />
              </svg>
            )}
            <span>Continue with Google</span>
          </Button>

          <Button
            className="w-full"
            variant="outline"
            disabled={submitting !== null || !isFirebaseConfigured}
            onClick={() => handleSignIn("github")}
          >
            {submitting === "github" ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Github className="h-4 w-4" />
            )}
            <span>Continue with GitHub</span>
          </Button>

          <div className="relative py-1">
            <div className="absolute inset-0 flex items-center">
              <span className="w-full border-t border-subtle" />
            </div>
            <div className="relative flex justify-center text-[10px] uppercase tracking-wider">
              <span className="bg-panel px-2 text-ink-muted">Instant Evaluator Sandbox</span>
            </div>
          </div>

          <Button
            className="w-full border-primary/40 bg-primary/10 text-ink-primary hover:bg-primary/20"
            variant="outline"
            disabled={submitting !== null || !isFirebaseConfigured}
            onClick={() => handleSignIn("demo")}
          >
            {submitting === "demo" ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Sparkles className="h-4 w-4 text-primary" />
            )}
            <span>Try Live Demo</span>
          </Button>

          <div className="space-y-1 pt-2 text-center text-[11px] text-ink-muted">
            <div className="flex items-center justify-center gap-1.5">
              <ShieldCheck className="h-3.5 w-3.5 text-status-success" />
              <span>Tokens verified server-side via Firebase Admin SDK</span>
            </div>
            <p>GitHub repository access is authorized separately via DevFix GitHub App.</p>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
