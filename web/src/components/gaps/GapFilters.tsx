"use client";

const FAMILIES = ["", "coverage", "consistency", "staleness", "optimization", "infrastructure"];
const SEVERITIES = ["", "low", "medium", "high", "critical"];

export function GapFilters({
  family,
  severity,
  onFamily,
  onSeverity,
}: {
  family: string;
  severity: string;
  onFamily: (v: string) => void;
  onSeverity: (v: string) => void;
}) {
  return (
    <div className="flex flex-wrap items-center gap-3 text-sm">
      <Select label="Family" value={family} options={FAMILIES} onChange={onFamily} />
      <Select label="Min severity" value={severity} options={SEVERITIES} onChange={onSeverity} />
    </div>
  );
}

function Select({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: string;
  options: string[];
  onChange: (v: string) => void;
}) {
  return (
    <label className="flex items-center gap-2 text-neutral-400">
      {label}
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="rounded-md border border-neutral-700 bg-neutral-900 px-2 py-1 text-neutral-100"
      >
        {options.map((o) => (
          <option key={o} value={o}>
            {o === "" ? "all" : o}
          </option>
        ))}
      </select>
    </label>
  );
}
