"use client";
import { useSyncExternalStore } from "react";
type Appearance = "light" | "dark" | "system";
const key = "aegis.browser.appearance";
const event = "aegis:appearance";
let fallback: Appearance | null = null;
export function readBrowserAppearance(): Appearance | null {
  try { const value = window.localStorage.getItem(key); return value === "light" || value === "dark" || value === "system" ? value : fallback; } catch { return fallback; }
}
export function setBrowserAppearance(value: Appearance) {
  fallback = value;
  try { window.localStorage.setItem(key,value); } catch { /* browser storage may be blocked */ }
  window.dispatchEvent(new Event(event));
}
function subscribe(callback: () => void) {
  window.addEventListener(event,callback); window.addEventListener("storage",callback);
  return () => { window.removeEventListener(event,callback); window.removeEventListener("storage",callback); };
}
export function useBrowserAppearance() { return useSyncExternalStore(subscribe,readBrowserAppearance,()=>null); }
