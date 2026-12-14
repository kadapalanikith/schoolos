"use client";

import { Monitor, Moon, Sun } from "lucide-react";
import * as React from "react";
import { cn } from "../lib/cn";

export type ThemePreference = "light" | "dark" | "system";
const STORAGE_KEY = "schoolos-theme";

/**
 * Inline, render-blocking script for <head>: applies the saved/system theme before
 * first paint so there is no light→dark flash. Content is a static string.
 */
export const themeInitScript = `(function(){try{var p=localStorage.getItem("${STORAGE_KEY}")||"system";var d=p==="dark"||(p==="system"&&matchMedia("(prefers-color-scheme: dark)").matches);document.documentElement.dataset.theme=d?"dark":"light";}catch(e){}})();`;

function apply(pref: ThemePreference) {
  const dark = pref === "dark" || (pref === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
}

export function useTheme() {
  const [pref, setPref] = React.useState<ThemePreference>("system");
  React.useEffect(() => {
    setPref((localStorage.getItem(STORAGE_KEY) as ThemePreference | null) ?? "system");
  }, []);
  React.useEffect(() => {
    if (pref !== "system") return;
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const onChange = () => apply("system");
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, [pref]);
  const set = React.useCallback((p: ThemePreference) => {
    localStorage.setItem(STORAGE_KEY, p);
    setPref(p);
    apply(p);
  }, []);
  return { preference: pref, setPreference: set };
}

const options = [
  { value: "light", label: "Light theme", Icon: Sun },
  { value: "dark", label: "Dark theme", Icon: Moon },
  { value: "system", label: "Use device theme", Icon: Monitor },
] as const;

export function ThemeToggle({ className }: { className?: string }) {
  const { preference, setPreference } = useTheme();
  return (
    <div
      role="radiogroup"
      aria-label="Colour theme"
      className={cn("inline-flex rounded-md border border-border bg-surface-sunken p-0.5", className)}
    >
      {options.map(({ value, label, Icon }) => (
        <button
          key={value}
          type="button"
          role="radio"
          aria-checked={preference === value}
          aria-label={label}
          title={label}
          onClick={() => setPreference(value)}
          className="inline-flex size-8 items-center justify-center rounded-[7px] text-muted-foreground transition-colors hover:text-foreground aria-checked:bg-surface aria-checked:text-foreground aria-checked:shadow-sm"
        >
          <Icon className="size-4" aria-hidden />
        </button>
      ))}
    </div>
  );
}
