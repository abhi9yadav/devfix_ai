import React from "react";
import { NavLink, Outlet } from "react-router-dom";
import { Cpu, Github, Palette, Shield, User } from "lucide-react";
import { cn } from "@/lib/utils";

const SETTINGS_LINKS = [
  { to: "/app/settings/profile", label: "Profile", icon: User },
  { to: "/app/settings/github", label: "GitHub Connection", icon: Github },
  { to: "/app/settings/ai-providers", label: "AI Providers", icon: Cpu },
  { to: "/app/settings/appearance", label: "Appearance", icon: Palette },
  { to: "/app/settings/privacy", label: "Privacy & Data", icon: Shield },
];

export function SettingsLayout() {
  return (
    <div className="mx-auto max-w-6xl p-6">
      <div className="mb-6 border-b border-subtle pb-4">
        <h1 className="text-2xl font-semibold tracking-tight">Settings</h1>
        <p className="mt-1 text-xs text-ink-secondary">
          Configure your profile, GitHub OAuth authorization, multi-provider AI routing, and privacy controls.
        </p>
      </div>

      <div className="flex flex-col gap-6 md:flex-row">
        <nav className="w-full shrink-0 space-y-1 md:w-52" aria-label="Settings sections">
          {SETTINGS_LINKS.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                className={({ isActive }) =>
                  cn(
                    "flex items-center gap-2.5 rounded-md px-3 py-2 text-xs font-medium transition-colors",
                    isActive
                      ? "bg-elevated text-ink-primary"
                      : "text-ink-secondary hover:bg-hover/60 hover:text-ink-primary"
                  )
                }
              >
                <Icon className="h-3.5 w-3.5" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}
        </nav>

        <div className="min-w-0 flex-1">
          <Outlet />
        </div>
      </div>
    </div>
  );
}
