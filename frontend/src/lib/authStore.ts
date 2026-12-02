import { create } from "zustand";

export type UserRole =
  | "customer"
  | "kitchen_staff"
  | "service_staff"
  | "cashier"
  | "manager";

export interface UserProfile {
  id: string;
  display_name: string;
  preferred_language: "en" | "ur";
  push_notifications_enabled: boolean;
}

export interface User {
  id: string;
  restaurant_id: string;
  email?: string;
  phone_number?: string;
  role: UserRole;
  is_active: boolean;
  is_verified: boolean;
  profile?: UserProfile;
}

interface AuthState {
  token: string | null;
  user: User | null;
  role: UserRole | null;
  isAuthenticated: boolean;
  language: "en" | "ur";
  setAuth: (token: string, user: User) => void;
  setLanguage: (lang: "en" | "ur") => void;
  logout: () => void;
}

// "Remember this device" unticked: the login lives only until the browser is closed.
// sessionStorage dies with the browser, so a session-only login without its marker is a stale one.
if (typeof window !== "undefined") {
  try {
    if (localStorage.getItem("mezflow_session_only") === "1" && !sessionStorage.getItem("mezflow_alive")) {
      ["mezflow_token", "mezflow_role", "mezflow_restaurant_id", "mezflow_session_only"].forEach((k) =>
        localStorage.removeItem(k)
      );
    }
  } catch {
    // storage blocked (private mode): nothing to clean up
  }
}

export function rememberThisDevice(remember: boolean) {
  if (typeof window === "undefined") return;
  if (remember) {
    localStorage.removeItem("mezflow_session_only");
  } else {
    localStorage.setItem("mezflow_session_only", "1");
    sessionStorage.setItem("mezflow_alive", "1");
  }
}

export const useAuthStore = create<AuthState>((set) => ({
  token: typeof window !== "undefined" ? localStorage.getItem("mezflow_token") : null,
  user: null,
  role: null,
  isAuthenticated:
    typeof window !== "undefined" ? !!localStorage.getItem("mezflow_token") : false,
  language: "en",

  setAuth: (token: string, user: User) => {
    if (typeof window !== "undefined") {
      localStorage.setItem("mezflow_token", token);
      localStorage.setItem("mezflow_role", user.role);
      localStorage.setItem("mezflow_restaurant_id", user.restaurant_id);
    }
    set({
      token,
      user,
      role: user.role,
      isAuthenticated: true,
      language: user.profile?.preferred_language || "en",
    });
  },

  setLanguage: (lang: "en" | "ur") => {
    if (typeof document !== "undefined") {
      document.documentElement.dir = lang === "ur" ? "rtl" : "ltr";
      document.documentElement.lang = lang;
    }
    set({ language: lang });
  },

  logout: () => {
    if (typeof window !== "undefined") {
      localStorage.removeItem("mezflow_token");
      localStorage.removeItem("mezflow_role");
      localStorage.removeItem("mezflow_restaurant_id");
      localStorage.removeItem("mezflow_session_only");
    }
    set({
      token: null,
      user: null,
      role: null,
      isAuthenticated: false,
    });
  },
}));

/** Signed-in user's id from the saved token (works after a page reload, when the store is empty). */
export function currentUserId(): string | null {
  if (typeof window === "undefined") return null;
  const token = localStorage.getItem("mezflow_token");
  if (!token) return null;
  try {
    const payload = JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
    return typeof payload.sub === "string" ? payload.sub : null;
  } catch {
    return null;
  }
}
