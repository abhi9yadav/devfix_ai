import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  ArrowRight,
  CheckCircle2,
  Code2,
  Cpu,
  GitBranch,
  GitPullRequest,
  Loader2,
  Lock,
  ShieldCheck,
  Sparkles,
  Zap,
} from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";

const STAGES = [
  {
    id: "planner",
    label: "1. Planner",
    title: "Selective Repository Retrieval",
    desc: "Decomposes your bug report or scan request into a structured plan and targets only relevant source files within token budgets.",
    file: "backend/server.js",
    lines: [
      "import express from 'express';",
      "",
      "const app = express();",
      "app.use(express.json());",
      "",
      "app.get('/api', async (req, res) => {",
      "  const data = await fetchData(); // Missing try/catch",
      "  res.json(data);",
      "});",
    ],
  },
  {
    id: "detector",
    label: "2. Static + AI Detector",
    title: "Confirmed Static Analysis + AI Hypotheses",
    desc: "Combines Python AST, Ruff, Bandit, and Tree-sitter checks with multi-provider LLM reasoning to isolate line-level root causes.",
    file: "python_service/pricing.py",
    lines: [
      "def calculate_discounted_price(price: float, discount_percent: float):",
      "  # [HIGH] Returns discount amount instead of final discounted price",
      "  discount_amount = price * (discount_percent / 100.0)",
      "  return round(discount_amount, 2)",
    ],
  },
  {
    id: "fixer",
    label: "3. Fix & Validate",
    title: "Targeted Diffs with Bounded Auto-Retry",
    desc: "Synthesizes minimal unified diffs, dry-runs patch application, verifies AST/syntax & static rules, and auto-retries up to 3 times.",
    file: "python_service/pricing.py (diff)",
    lines: [
      "- return round(discount_amount, 2)",
      "+ if price < 0 or not (0 <= discount_percent <= 100):",
      "+     raise ValueError('Invalid price or discount')",
      "+ return round(price * (1 - discount_percent / 100.0), 2)",
    ],
  },
  {
    id: "pr",
    label: "4. Human Approval & PR",
    title: "Side-by-Side Diff Review Before Any GitHub Write",
    desc: "Inspect original vs proposed code in Monaco Diff Editor. Only after explicit approval and SHA verification does DevFix open a PR.",
    file: "PR #17 • devfix/fix-pricing",
    lines: [
      "branch: devfix/fix-pricing",
      "base:   main (SHA verified)",
      "checks: AST valid • Ruff passed • Risk: LOW",
      "status: READY_FOR_HUMAN_MERGE",
    ],
  },
];

export function LandingPage() {
  const { firebaseUser, startDemoSession } = useAuth();
  const navigate = useNavigate();
  const [stage, setStage] = useState(STAGES[0]);
  const [startingDemo, setStartingDemo] = useState(false);
  const [demoError, setDemoError] = useState<string | null>(null);

  const handleTryDemo = async () => {
    setDemoError(null);
    setStartingDemo(true);
    try {
      await startDemoSession();
      navigate("/app/dashboard");
    } catch (err) {
      setDemoError(err instanceof Error ? err.message : "Failed to start demo workspace");
    } finally {
      setStartingDemo(false);
    }
  };

  return (
    <div className="bg-app text-ink-primary">
      {/* Hero */}
      <section className="mx-auto max-w-6xl px-4 pb-14 pt-16 sm:px-6 lg:pt-20">
        <div className="max-w-3xl space-y-5">
          <Badge variant="default">
            <Sparkles className="h-3 w-3" />
            Autonomous Software Engineering Agent
          </Badge>
          <h1 className="text-4xl font-bold tracking-tight sm:text-5xl">
            From Bugs to Pull Requests, Powered by AI.
          </h1>
          <p className="text-base text-ink-secondary leading-relaxed">
            Connect your repository, detect issues, generate validated fixes, and create pull
            requests with an autonomous AI engineering agent.
          </p>
          <div className="flex flex-wrap items-center gap-3 pt-1">
            <Button size="lg" onClick={handleTryDemo} disabled={startingDemo}>
              {startingDemo ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Sparkles className="h-4 w-4" />
              )}
              <span>Try Live Demo</span>
            </Button>
            <Link to={firebaseUser ? "/app/dashboard" : "/login"}>
              <Button variant="outline" size="lg">
                <span>Get Started</span>
                <ArrowRight className="h-4 w-4" />
              </Button>
            </Link>
          </div>
          {demoError && (
            <p className="text-xs text-status-error">{demoError}</p>
          )}
        </div>

        {/* Authentic IDE Workspace Preview */}
        <div
          id="workflow"
          className="mt-14 overflow-hidden rounded-lg border border-subtle bg-panel"
        >
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-subtle bg-sidebar px-3 py-2">
            <div className="flex flex-wrap gap-1">
              {STAGES.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => setStage(s)}
                  className={`rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                    stage.id === s.id
                      ? "bg-primary text-primary-foreground"
                      : "text-ink-secondary hover:bg-hover hover:text-ink-primary"
                  }`}
                >
                  {s.label}
                </button>
              ))}
            </div>
            <div className="flex items-center gap-2 font-mono text-[11px] text-ink-muted">
              <span className="h-2 w-2 rounded-full bg-status-success" />
              <span>Auto · Groq / OpenRouter</span>
            </div>
          </div>

          <div className="grid lg:grid-cols-12">
            <div className="border-b border-subtle p-5 lg:col-span-5 lg:border-b-0 lg:border-r space-y-3">
              <p className="font-mono text-[11px] uppercase tracking-wider text-primary">
                {stage.label}
              </p>
              <h2 className="text-lg font-semibold">{stage.title}</h2>
              <p className="text-xs text-ink-secondary leading-relaxed">{stage.desc}</p>
              <div className="pt-2 space-y-1.5 text-xs text-ink-secondary">
                <div className="flex items-center gap-2">
                  <CheckCircle2 className="h-3.5 w-3.5 text-status-success" />
                  <span>Deterministic AST, Ruff, Bandit & Tree-sitter validation</span>
                </div>
                <div className="flex items-center gap-2">
                  <CheckCircle2 className="h-3.5 w-3.5 text-status-success" />
                  <span>Automatic Groq ↔ OpenRouter rate-limit failover</span>
                </div>
              </div>
            </div>

            <div className="bg-app p-4 font-mono text-xs lg:col-span-7">
              <div className="mb-3 flex items-center justify-between border-b border-subtle pb-2 text-[11px] text-ink-muted">
                <span>{stage.file}</span>
                <span>read-only preview</span>
              </div>
              <div className="space-y-1 overflow-x-auto">
                {stage.lines.map((ln, idx) => (
                  <div key={idx} className="flex gap-4">
                    <span className="w-5 select-none text-right text-ink-muted">{idx + 1}</span>
                    <span
                      className={
                        ln.startsWith("+")
                          ? "text-status-success"
                          : ln.startsWith("-")
                          ? "text-status-error"
                          : "text-ink-primary"
                      }
                    >
                      {ln || " "}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Capabilities */}
      <section id="features" className="border-t border-subtle bg-sidebar/50 py-16">
        <div className="mx-auto max-w-6xl px-4 sm:px-6">
          <div className="mb-8 max-w-2xl">
            <h2 className="text-2xl font-semibold tracking-tight">
              Built for Real Engineering Workflows
            </h2>
            <p className="mt-1.5 text-xs text-ink-secondary">
              Combining IDE file exploration, structured issue triage, automated validation, and human-approved pull requests.
            </p>
          </div>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {[
              {
                icon: Code2,
                title: "IDE Repository Workspace",
                desc: "Resizable explorer, multi-tab Monaco Editor, branch switcher, issue line markers, and persistent output logs.",
              },
              {
                icon: ShieldCheck,
                title: "Static + AI Issue Detection",
                desc: "Distinguishes confirmed Ruff, Bandit, AST, and Tree-sitter findings from AI-generated hypotheses with evidence.",
              },
              {
                icon: Cpu,
                title: "Multi-Provider AI Gateway",
                desc: "Dynamic model discovery across Groq and OpenRouter with circuit breakers, cooldowns, and free-only protection.",
              },
              {
                icon: Zap,
                title: "Real-Time SSE Execution",
                desc: "Follow Planner, Explorer, Detector, Fixer, Validator, and Reviewer steps plus tool call latencies live.",
              },
              {
                icon: GitPullRequest,
                title: "Human-in-the-Loop PR Review",
                desc: "Side-by-side and unified Monaco diff comparison with explicit Approve, Revise, Reject, and PR creation controls.",
              },
              {
                icon: Lock,
                title: "Security-First Architecture",
                desc: "Blocks .env and key files, redacts secrets before LLM calls, verifies base commit SHA, and never pushes to main.",
              },
            ].map((feat) => {
              const Icon = feat.icon;
              return (
                <div
                  key={feat.title}
                  className="rounded-lg border border-subtle bg-panel p-4 space-y-2"
                >
                  <div className="flex h-8 w-8 items-center justify-center rounded-md bg-primary/15 text-primary">
                    <Icon className="h-4 w-4" />
                  </div>
                  <h3 className="text-sm font-semibold">{feat.title}</h3>
                  <p className="text-xs text-ink-secondary leading-relaxed">{feat.desc}</p>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* GitHub Integration */}
      <section id="github" className="border-t border-subtle py-16">
        <div className="mx-auto grid max-w-6xl gap-8 px-4 sm:px-6 lg:grid-cols-2 lg:items-center">
          <div className="space-y-3">
            <Badge variant="success">GitHub OAuth & Read-Only Demo Mode</Badge>
            <h2 className="text-2xl font-semibold tracking-tight">
              Strict Write Gates & Stale-Patch Protection
            </h2>
            <p className="text-xs text-ink-secondary leading-relaxed">
              Connect via GitHub OAuth with Fernet-encrypted tokens, scan any public GitHub URL, or
              explore the bundled Python + TypeScript Demo Repository safely without granting write access.
            </p>
            <ul className="space-y-2 pt-1 text-xs text-ink-secondary">
              <li className="flex items-center gap-2">
                <GitBranch className="h-3.5 w-3.5 text-status-success" />
                <span>Dedicated feature branches created only after explicit human approval</span>
              </li>
              <li className="flex items-center gap-2">
                <ShieldCheck className="h-3.5 w-3.5 text-status-success" />
                <span>Live HEAD SHA verification invalidates stale patches automatically</span>
              </li>
            </ul>
          </div>
          <div className="rounded-lg border border-subtle bg-panel p-5 font-mono text-xs space-y-1.5">
            <div className="text-ink-muted"># Verified Pull Request Flow</div>
            <div className="text-status-success">branch: devfix/fix-pricing-8a2f</div>
            <div>base: main (commit SHA matched)</div>
            <div>checks: patch_apply=pass • syntax_ast=pass • ruff=pass</div>
            <div className="pt-1 text-primary">approval: EXPLICIT_HUMAN_APPROVED</div>
          </div>
        </div>
      </section>
    </div>
  );
}
