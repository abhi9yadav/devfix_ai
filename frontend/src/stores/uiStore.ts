import { create } from "zustand";
import { persist } from "zustand/middleware";

export type ActiveModal =
  | { type: "connect_repo"; initialTab?: "url" | "github" }
  | { type: "start_scan"; repositoryId: string; repositoryName?: string }
  | { type: "disconnect_repo"; repositoryId: string; repositoryName: string }
  | { type: "shortcuts" }
  | { type: "upgrade_demo" }
  | { type: "delete_account" }
  | null;

export type ActiveDrawer =
  | { type: "issue"; issueId: string }
  | { type: "pull_request"; prId: string }
  | { type: "notifications" }
  | { type: "repository"; repositoryId: string }
  | null;

export interface NotificationItem {
  id: string;
  title: string;
  description: string;
  level: "info" | "success" | "warning" | "error";
  link?: string;
  timestamp: string;
  read: boolean;
}

interface UIState {
  sidebarCollapsed: boolean;
  demoBannerDismissed: boolean;
  mobileSidebarOpen: boolean;
  commandPaletteOpen: boolean;
  activeModal: ActiveModal;
  activeDrawer: ActiveDrawer;
  notifications: NotificationItem[];

  setSidebarCollapsed: (collapsed: boolean) => void;
  setDemoBannerDismissed: (dismissed: boolean) => void;
  toggleSidebar: () => void;
  setMobileSidebarOpen: (open: boolean) => void;
  setCommandPaletteOpen: (open: boolean) => void;
  openModal: (modal: ActiveModal) => void;
  closeModal: () => void;
  openDrawer: (drawer: ActiveDrawer) => void;
  closeDrawer: () => void;
  pushNotification: (item: Omit<NotificationItem, "id" | "timestamp" | "read">) => void;
  markAllNotificationsRead: () => void;
  clearNotifications: () => void;
}

export const useUIStore = create<UIState>()(
  persist(
    (set) => ({
      sidebarCollapsed: false,
      demoBannerDismissed: false,
      mobileSidebarOpen: false,
      commandPaletteOpen: false,
      activeModal: null,
      activeDrawer: null,
      notifications: [],

      setSidebarCollapsed: (sidebarCollapsed) => set({ sidebarCollapsed }),
      setDemoBannerDismissed: (demoBannerDismissed) => set({ demoBannerDismissed }),
      toggleSidebar: () => set((s) => ({ sidebarCollapsed: !s.sidebarCollapsed })),
      setMobileSidebarOpen: (mobileSidebarOpen) => set({ mobileSidebarOpen }),
      setCommandPaletteOpen: (commandPaletteOpen) => set({ commandPaletteOpen }),
      openModal: (activeModal) => set({ activeModal }),
      closeModal: () => set({ activeModal: null }),
      openDrawer: (activeDrawer) => set({ activeDrawer }),
      closeDrawer: () => set({ activeDrawer: null }),
      pushNotification: (item) =>
        set((s) => ({
          notifications: [
            {
              ...item,
              id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
              timestamp: new Date().toISOString(),
              read: false,
            },
            ...s.notifications,
          ].slice(0, 40),
        })),
      markAllNotificationsRead: () =>
        set((s) => ({
          notifications: s.notifications.map((n) => ({ ...n, read: true })),
        })),
      clearNotifications: () => set({ notifications: [] }),
    }),
    {
      name: "devfix-ui-prefs",
      // Persist only non-sensitive UI preferences
      partialize: (state) => ({
        sidebarCollapsed: state.sidebarCollapsed,
        demoBannerDismissed: state.demoBannerDismissed,
      }),
    }
  )
);
