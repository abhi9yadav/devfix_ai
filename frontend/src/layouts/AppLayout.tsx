import React from "react";
import { Outlet } from "react-router-dom";
import { AppSidebar } from "@/components/navigation/AppSidebar";
import { AppHeader } from "@/components/navigation/AppHeader";
import { CommandPalette } from "@/components/navigation/CommandPalette";
import { GlobalOverlays } from "@/components/shared/GlobalOverlays";
import { DemoBanner } from "@/components/shared/DemoBanner";
import { useKeyboardShortcuts } from "@/hooks/useKeyboardShortcuts";

export function AppLayout() {
  useKeyboardShortcuts();

  return (
    <div className="flex h-screen overflow-hidden bg-app text-ink-primary">
      <AppSidebar />
      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        <AppHeader />
        <DemoBanner />
        <main className="flex-1 overflow-y-auto">
          <Outlet />
        </main>
      </div>
      <CommandPalette />
      <GlobalOverlays />
    </div>
  );
}
