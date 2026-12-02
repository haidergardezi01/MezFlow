"use client";

import { useState, useEffect } from "react";
import { UrgencyLevel } from "@/types/kds";

const WARNING_SHARE = 0.8; // amber at 80% of the expected time (same rule as the backend)

/**
 * Ticket clock: runs from the start of preparation (from placement while the ticket
 * still waits) and stops once the food is ready. Delayed when it passes the
 * expected preparation time of the slowest dish.
 */
export function useElapsedTimer(
  startAt: string,
  targetPrepMinutes: number = 15,
  stoppedAt?: string | null
) {
  const calculateElapsed = () => {
    const end = stoppedAt ? new Date(stoppedAt).getTime() : Date.now();
    return Math.max(0, Math.floor((end - new Date(startAt).getTime()) / 1000));
  };

  const [elapsedSeconds, setElapsedSeconds] = useState(calculateElapsed);

  useEffect(() => {
    setElapsedSeconds(calculateElapsed());
    if (stoppedAt) return;
    const interval = setInterval(() => setElapsedSeconds(calculateElapsed()), 1000);
    return () => clearInterval(interval);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [startAt, stoppedAt]);

  const minutes = Math.floor(elapsedSeconds / 60);
  const formattedTime = `${String(minutes).padStart(2, "0")}:${String(elapsedSeconds % 60).padStart(2, "0")}`;

  const targetSeconds = targetPrepMinutes * 60;
  let urgency: UrgencyLevel = "NORMAL";
  if (!stoppedAt) {
    if (elapsedSeconds > targetSeconds) urgency = "DELAYED";
    else if (elapsedSeconds >= targetSeconds * WARNING_SHARE) urgency = "WARNING";
  }

  return { elapsedSeconds, formattedTime, urgency };
}
