"use client";

import { ToggleGroup } from "radix-ui";
import type * as React from "react";
import { cn } from "../lib/cn";

export interface SegmentOption<T extends string> {
  value: T;
  label: string;
  icon?: React.ReactNode;
  /** Classes applied when this option is selected (e.g. semantic colours). */
  activeClassName?: string;
}

export interface SegmentedProps<T extends string> {
  value: T;
  onValueChange: (value: T) => void;
  options: ReadonlyArray<SegmentOption<T>>;
  "aria-label": string;
  size?: "md" | "lg";
  className?: string;
}

/** Single-choice segmented control (radio semantics, arrow-key navigation via Radix). */
export function Segmented<T extends string>({ value, onValueChange, options, size = "md", className, ...aria }: SegmentedProps<T>) {
  return (
    <ToggleGroup.Root
      type="single"
      value={value}
      onValueChange={(v) => v && onValueChange(v as T)}
      aria-label={aria["aria-label"]}
      className={cn("inline-flex max-w-full flex-wrap rounded-md border border-border bg-surface-sunken p-0.5", className)}
    >
      {options.map((o) => (
        <ToggleGroup.Item
          key={o.value}
          value={o.value}
          aria-label={o.label}
          className={cn(
            "inline-flex items-center justify-center gap-1.5 rounded-[7px] px-3 font-medium text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring data-[state=on]:bg-surface data-[state=on]:text-foreground data-[state=on]:shadow-sm [&_svg]:size-4",
            size === "lg" ? "h-11 min-w-11 text-base" : "h-9 min-w-9 text-sm",
            value === o.value && o.activeClassName,
          )}
        >
          {o.icon}
          <span className={o.icon ? "sr-only sm:not-sr-only" : undefined}>{o.label}</span>
        </ToggleGroup.Item>
      ))}
    </ToggleGroup.Root>
  );
}
