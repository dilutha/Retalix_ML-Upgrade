"use client";

import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";

export type Option = { value: string; label: string };
export const ALL = "__all__";

/** Labelled single-select used in filter bars. `value === undefined` means "all". */
export function FilterSelect({ label, value, options, onChange, allLabel = "All", className }: {
  label: string;
  value: string | undefined;
  options: Option[];
  onChange: (value: string | undefined) => void;
  allLabel?: string;
  className?: string;
}) {
  const items = [{ value: ALL, label: allLabel }, ...options];
  return (
    <label className={className ?? "flex min-w-36 flex-col gap-1"}>
      <span className="text-xs font-medium text-muted-foreground">{label}</span>
      <Select
        items={items}
        value={value ?? ALL}
        onValueChange={(v) => onChange(v === ALL || v == null ? undefined : String(v))}
      >
        <SelectTrigger className="w-full" aria-label={label}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {items.map((o) => (
            <SelectItem key={o.value} value={o.value}>
              {o.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </label>
  );
}
