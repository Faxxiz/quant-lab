import { NumberField as NumberFieldPrimitive } from "@base-ui/react/number-field";
import { Minus, Plus } from "lucide-react";
import { cn } from "cn";

type NumberFieldProps = {
  value: number;
  onValueChange: (value: number) => void;
  min: number;
  max: number;
  label: string;
  disabled?: boolean;
  className?: string;
};

export function NumberField({
  value,
  onValueChange,
  min,
  max,
  label,
  disabled = false,
  className,
}: NumberFieldProps) {
  return (
    <NumberFieldPrimitive.Root
      value={value}
      onValueChange={(next) => {
        if (next !== null) onValueChange(next);
      }}
      min={min}
      max={max}
      disabled={disabled}
      className={cn("number-field", className)}
    >
      <NumberFieldPrimitive.Group className="number-field-group">
        <NumberFieldPrimitive.Decrement
          aria-label={`Decrease ${label}`}
          className="number-field-stepper"
        >
          <Minus aria-hidden="true" />
        </NumberFieldPrimitive.Decrement>
        <NumberFieldPrimitive.Input
          aria-label={label}
          className="number-field-input"
        />
        <NumberFieldPrimitive.Increment
          aria-label={`Increase ${label}`}
          className="number-field-stepper"
        >
          <Plus aria-hidden="true" />
        </NumberFieldPrimitive.Increment>
      </NumberFieldPrimitive.Group>
    </NumberFieldPrimitive.Root>
  );
}
