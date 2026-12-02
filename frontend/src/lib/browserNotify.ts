/**
 * Browser (system) notifications on top of the in-app toasts.
 * Permission is only asked after a user tap (browsers block it otherwise).
 */
export function notificationsSupported(): boolean {
  return typeof window !== "undefined" && "Notification" in window;
}

export function notificationsAllowed(): boolean {
  return notificationsSupported() && Notification.permission === "granted";
}

export async function askNotificationPermission(): Promise<boolean> {
  if (!notificationsSupported()) return false;
  if (Notification.permission === "granted") return true;
  if (Notification.permission === "denied") return false;
  try {
    return (await Notification.requestPermission()) === "granted";
  } catch {
    return false;
  }
}

/** Shows a system notification when allowed; `tag` replaces an older one with the same tag. */
export function browserNotify(title: string, body: string, tag?: string): void {
  if (!notificationsAllowed()) return;
  try {
    const n = new Notification(title, { body, tag, icon: "/favicon.ico" });
    n.onclick = () => {
      window.focus();
      n.close();
    };
  } catch {
    // Some mobile browsers only allow notifications from a service worker; the in-app toast still shows.
  }
}
