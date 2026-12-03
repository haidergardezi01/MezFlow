"use client";

import { useEffect, useRef, useState } from "react";
import { getWebSocketBaseUrl } from "@/lib/ws";

/**
 * Live staff feed for waiter / cashier / console screens.
 * Listens to the restaurant's staff channel and calls `refresh` on every event,
 * and also refreshes every `pollMs` so the screen stays right if the socket drops
 * (serverless hosts can close sockets at any time).
 */
export function useStaffFeed(refresh: () => void, pollMs = 4000, onEvent?: (event: any) => void) {
  const [live, setLive] = useState(false);
  const refreshRef = useRef(refresh);
  refreshRef.current = refresh;
  const onEventRef = useRef(onEvent);
  onEventRef.current = onEvent;

  useEffect(() => {
    const restaurantId = localStorage.getItem("mezflow_restaurant_id");
    const token = localStorage.getItem("mezflow_token");
    let ws: WebSocket | null = null;
    let retry: ReturnType<typeof setTimeout> | null = null;
    let attempts = 0;
    let stopped = false;
    let debounce: ReturnType<typeof setTimeout> | null = null;

    const connect = () => {
      if (!restaurantId || !token || stopped) return;
      ws = new WebSocket(`${getWebSocketBaseUrl()}/ws/kds/${restaurantId}?token=${encodeURIComponent(token)}`);
      ws.onopen = () => {
        attempts = 0;
        setLive(true);
        refreshRef.current(); // catch anything missed while disconnected
      };
      ws.onmessage = (e) => {
        if (e.data === "pong") return;
        let data: any = null;
        try {
          data = JSON.parse(e.data);
          onEventRef.current?.(data);
        } catch {
          // non-JSON frame
        }
        // Housekeeping and kitchen item ticks do not change the floor
        if (data && ["CONNECTED", "RELAY", "ITEM_STATUS_UPDATED"].includes(data.event)) return;
        // Several events often arrive together: refresh once
        if (debounce) clearTimeout(debounce);
        debounce = setTimeout(() => refreshRef.current(), 300);
      };
      ws.onclose = () => {
        setLive(false);
        if (stopped) return;
        attempts += 1;
        retry = setTimeout(connect, Math.min(30000, 1000 * 2 ** attempts));
      };
      ws.onerror = () => ws?.close();
    };

    refreshRef.current();
    connect();
    const poll = setInterval(() => refreshRef.current(), pollMs);
    return () => {
      stopped = true;
      clearInterval(poll);
      if (debounce) clearTimeout(debounce);
      if (retry) clearTimeout(retry);
      ws?.close();
    };
  }, [pollMs]);

  return { live };
}
