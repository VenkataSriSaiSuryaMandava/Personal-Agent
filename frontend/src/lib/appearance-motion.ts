"use client";

import { useSyncExternalStore } from "react";
const key = "aegis-visual-motion";
function read() { try { return localStorage.getItem(key) !== "off"; } catch { return true; } }
function subscribe(callback: () => void) {
  window.addEventListener("storage", callback);
  window.addEventListener(key, callback);
  return () => { window.removeEventListener("storage", callback); window.removeEventListener(key, callback); };
}
export function useVisualMotion() { return useSyncExternalStore(subscribe, read, () => true); }
export function setVisualMotion(enabled: boolean) {
  try { localStorage.setItem(key, enabled ? "on" : "off"); } catch { return; }
  window.dispatchEvent(new Event(key));
}
