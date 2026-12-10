import React, { useEffect } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Loader2, ShieldAlert } from "lucide-react";
import { completeRedirectSignIn } from "@/lib/firebase";
import { useAuth } from "@/context/AuthContext";
import { Button } from "@/components/ui/button";

export function AuthCallbackPage() {
  const { firebaseUser, loading } = useAuth();
  const navigate = useNavigate();

  useEffect(() => {
    completeRedirectSignIn().finally(() => {
      if (firebaseUser) navigate("/app/dashboard", { replace: true });
    });
  }, [firebaseUser, navigate]);

  useEffect(() => {
    if (!loading && firebaseUser) {
      navigate("/app/dashboard", { replace: true });
    }
  }, [loading, firebaseUser, navigate]);

  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center gap-3 text-xs text-ink-secondary">
      <Loader2 className="h-5 w-5 animate-spin text-primary" />
      <span>Completing authentication...</span>
    </div>
  );
}

export function PrivacyPage() {
  return (
    <div className="mx-auto max-w-3xl space-y-5 px-4 py-12 text-xs text-ink-secondary leading-relaxed">
      <h1 className="text-2xl font-semibold text-ink-primary">Privacy & External AI Processing</h1>
      <p>
        DevFix AI analyzes only the source files you select or scan. Sensitive files such as{" "}
        <code className="font-mono">.env</code>, private keys, and service account credentials are
        excluded automatically, and detected secrets are redacted before leaving the backend.
      </p>
      <p>
        External inference requests are routed exclusively to providers you authorize (Groq and/or
        OpenRouter) under your configured privacy policy and free-only controls.
      </p>
      <Link to="/login">
        <Button size="sm">Back to Sign in</Button>
      </Link>
    </div>
  );
}

export function UnauthorizedPage() {
  return (
    <div className="flex min-h-[70vh] flex-col items-center justify-center gap-3 px-4 text-center">
      <ShieldAlert className="h-8 w-8 text-status-error" />
      <h1 className="text-xl font-semibold">Access Restricted</h1>
      <p className="max-w-md text-xs text-ink-secondary">
        You do not have permission to access this repository or resource.
      </p>
      <Link to="/app/dashboard">
        <Button size="sm">Return to Dashboard</Button>
      </Link>
    </div>
  );
}

export function NotFoundPage() {
  return (
    <div className="flex min-h-[70vh] flex-col items-center justify-center gap-3 px-4 text-center">
      <span className="font-mono text-3xl font-bold text-primary">404</span>
      <h1 className="text-lg font-semibold">Page not found</h1>
      <p className="text-xs text-ink-secondary">
        The requested DevFix AI route does not exist.
      </p>
      <Link to="/app/dashboard">
        <Button size="sm">Go to Dashboard</Button>
      </Link>
    </div>
  );
}
