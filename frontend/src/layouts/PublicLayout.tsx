import React, { useState } from "react";
import { Link, Outlet, useNavigate } from "react-router-dom";
import { Bot, ArrowRight, Loader2, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { useAuth } from "@/context/AuthContext";
import { Button } from "@/components/ui/button";

export function PublicLayout() {
  const { firebaseUser, startDemoSession } = useAuth();
  const navigate = useNavigate();
  const [startingDemo, setStartingDemo] = useState(false);

  const handleTryDemo = async () => {
    setStartingDemo(true);
    try {
      await startDemoSession();
      toast.success("Demo workspace initialized");
      navigate("/app/dashboard");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to start demo session");
    } finally {
      setStartingDemo(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col bg-app text-ink-primary">
      <header className="sticky top-0 z-30 border-b border-subtle bg-app/90 backdrop-blur-sm">
        <div className="mx-auto flex h-[52px] max-w-6xl items-center justify-between px-4 sm:px-6">
          <Link to="/" className="flex items-center gap-2.5">
            <div className="flex h-7 w-7 items-center justify-center rounded-md bg-primary text-primary-foreground">
              <Bot className="h-4 w-4" />
            </div>
            <span className="text-sm font-semibold tracking-tight">DevFix AI</span>
          </Link>

          <nav className="hidden items-center gap-6 text-xs font-medium text-ink-secondary md:flex">
            <a href="/#features" className="hover:text-ink-primary transition-colors">
              Features
            </a>
            <a href="/#workflow" className="hover:text-ink-primary transition-colors">
              How it works
            </a>
            <a href="/#github" className="hover:text-ink-primary transition-colors">
              GitHub
            </a>
            <Link to="/privacy" className="hover:text-ink-primary transition-colors">
              Privacy
            </Link>
          </nav>

          <div className="flex items-center gap-2">
            {firebaseUser ? (
              <Link to="/app/dashboard">
                <Button size="sm">
                  <span>Open Console</span>
                  <ArrowRight className="h-3.5 w-3.5" />
                </Button>
              </Link>
            ) : (
              <>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={handleTryDemo}
                  disabled={startingDemo}
                >
                  {startingDemo ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Sparkles className="h-3.5 w-3.5 text-primary" />
                  )}
                  <span>Try Live Demo</span>
                </Button>
                <Link to="/login">
                  <Button variant="ghost" size="sm">
                    Sign in
                  </Button>
                </Link>
                <Link to="/login">
                  <Button size="sm">
                    <span>Get Started</span>
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Button>
                </Link>
              </>
            )}
          </div>
        </div>
      </header>

      <main className="flex-1">
        <Outlet />
      </main>

      <footer className="border-t border-subtle py-8">
        <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-4 px-4 text-xs text-ink-muted sm:flex-row sm:px-6">
          <div className="flex items-center gap-2">
            <Bot className="h-4 w-4 text-primary" />
            <span>DevFix AI — Autonomous Software Engineering Agent</span>
          </div>
          <div className="flex items-center gap-4">
            <Link to="/privacy" className="hover:text-ink-primary">
              Privacy & AI Disclosure
            </Link>
            <Link to="/login" className="hover:text-ink-primary">
              Sign in
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
