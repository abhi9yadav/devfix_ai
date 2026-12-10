import { initializeApp, getApps } from "firebase/app";
import {
  getAuth,
  getRedirectResult,
  GoogleAuthProvider,
  GithubAuthProvider,
  signInWithPopup,
  signOut as firebaseSignOut,
  type Auth,
} from "firebase/auth";

const cleanEnv = (val: string | undefined) =>
  (val || "").trim().replace(/,$/, "").replace(/^["']|["']$/g, "");

const firebaseConfig = {
  apiKey: cleanEnv(import.meta.env.VITE_FIREBASE_API_KEY),
  authDomain: cleanEnv(import.meta.env.VITE_FIREBASE_AUTH_DOMAIN),
  projectId: cleanEnv(import.meta.env.VITE_FIREBASE_PROJECT_ID),
  storageBucket: cleanEnv(import.meta.env.VITE_FIREBASE_STORAGE_BUCKET),
  messagingSenderId: cleanEnv(import.meta.env.VITE_FIREBASE_MESSAGING_SENDER_ID),
  appId: cleanEnv(import.meta.env.VITE_FIREBASE_APP_ID),
};

export const isFirebaseConfigured = Boolean(
  firebaseConfig.apiKey && firebaseConfig.authDomain && firebaseConfig.projectId
);

const app = isFirebaseConfigured
  ? getApps().length > 0
    ? getApps()[0]
    : initializeApp(firebaseConfig)
  : null;

export const auth: Auth | null = app ? getAuth(app) : null;

async function desktopPopupSignIn(provider: GoogleAuthProvider | GithubAuthProvider) {
  if (!auth) {
    throw new Error("Firebase client configuration is missing.");
  }
  try {
    return await signInWithPopup(auth, provider);
  } catch (err: unknown) {
    const code = (err as { code?: string })?.code || "";
    if (code === "auth/popup-blocked") {
      throw new Error(
        "Sign-in popup was blocked by your browser. Allow popups for this site and click Continue again."
      );
    }
    if (code === "auth/popup-closed-by-user" || code === "auth/cancelled-popup-request") {
      throw new Error("Sign-in popup was closed before completion. Please try again.");
    }
    if (code === "auth/account-exists-with-different-credential") {
      throw new Error(
        "An account already exists with this email under another sign-in provider (Google or GitHub)."
      );
    }
    throw err;
  }
}

export async function signInWithGoogle() {
  const provider = new GoogleAuthProvider();
  provider.setCustomParameters({ prompt: "select_account" });
  return desktopPopupSignIn(provider);
}

export async function signInWithGithub() {
  const provider = new GithubAuthProvider();
  // Firebase Authentication is strictly for user identity; repository access is authorized separately via DevFix GitHub App.
  provider.addScope("read:user");
  return desktopPopupSignIn(provider);
}

export async function completeRedirectSignIn() {
  if (!auth) return null;
  try {
    return await getRedirectResult(auth);
  } catch {
    // Ignore stale/missing redirect state on partitioned browsers when using popup auth.
    return null;
  }
}

export async function signOutUser() {
  if (!auth) return;
  await firebaseSignOut(auth);
}
