import type { ComponentProps } from "react";
import { cn } from "cn";
import { Button as ShadcnButton } from "./button";

type ButtonProps = Omit<ComponentProps<typeof ShadcnButton>, "variant"> & {
  variant?:
    | "primary"
    | "secondary"
    | "quiet"
    | "default"
    | "outline"
    | "ghost"
    | "destructive"
    | "link";
};

export function Button({
  className = "",
  variant = "secondary",
  ...props
}: ButtonProps) {
  const mappedVariant =
    variant === "primary"
      ? "default"
      : variant === "quiet"
        ? "ghost"
        : variant === "secondary"
          ? "outline"
          : variant;
  return (
    <ShadcnButton
      variant={mappedVariant}
      className={cn("button", `button-${variant}`, className)}
      {...props}
    />
  );
}
