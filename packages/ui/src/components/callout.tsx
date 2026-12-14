import { type VariantProps, cva } from "class-variance-authority";
import { CircleAlert, CircleCheck, Info, TriangleAlert } from "lucide-react";
import type * as React from "react";
import { cn } from "../lib/cn";

const calloutVariants = cva("flex gap-3 rounded-lg border p-4 text-sm [&>svg]:mt-0.5 [&>svg]:size-5 [&>svg]:shrink-0", {
  variants: {
    tone: {
      info: "border-info/25 bg-info-soft text-foreground [&>svg]:text-info",
      success: "border-success/25 bg-success-soft text-foreground [&>svg]:text-success",
      warning: "border-warning/25 bg-warning-soft text-foreground [&>svg]:text-warning",
      danger: "border-danger/25 bg-danger-soft text-foreground [&>svg]:text-danger",
    },
  },
  defaultVariants: { tone: "info" },
});

const icons = { info: Info, success: CircleCheck, warning: TriangleAlert, danger: CircleAlert };

export interface CalloutProps extends React.HTMLAttributes<HTMLDivElement>, VariantProps<typeof calloutVariants> {
  title?: string;
}

export function Callout({ tone = "info", title, className, children, ...props }: CalloutProps) {
  const Icon = icons[tone ?? "info"];
  return (
    <div role={tone === "danger" ? "alert" : "status"} className={cn(calloutVariants({ tone }), className)} {...props}>
      <Icon aria-hidden />
      <div className="grid gap-1">
        {title ? <p className="font-semibold">{title}</p> : null}
        {children ? <div className="text-muted-foreground">{children}</div> : null}
      </div>
    </div>
  );
}
