"use client";

import { useFormatter, useTranslations } from "next-intl";
import { useId } from "react";

const UNITS = { minute: 1, hour: 60, day: 1440 } as const;
type Unit = keyof typeof UNITS;

/** Minutes in the largest unit that holds them exactly: 480 is 8 hours, 90 stays 90 minutes. */
export function inUnit(minutes: number): { value: number; unit: Unit } {
  const unit = minutes > 0 && minutes % UNITS.day === 0 ? "day" : minutes > 0 && minutes % UNITS.hour === 0 ? "hour" : "minute";
  return { value: minutes / UNITS[unit], unit };
}

export function useSpan() {
  const format = useFormatter();
  /** `beside`: the figure it is read against, so both show the same unit (28 hours of 24 hours, never of 1 day). */
  return (minutes: number, beside = minutes) => {
    const [mine, other] = [inUnit(minutes).unit, inUnit(beside).unit];
    const unit = minutes > 0 && beside > 0 && UNITS[other] < UNITS[mine] ? other : mine;
    return format.number(minutes / UNITS[unit], { style: "unit", unit, unitDisplay: "long" });
  };
}

/** Reads what `DurationField` holds; null when it is empty. */
export function minutesOf(data: FormData, name: string): number | null {
  const value = String(data.get(name) ?? "");
  return value === "" ? null : Number(value) * UNITS[String(data.get(`${name}_unit`)) as Unit];
}

/** A whole number and its unit. */
export function DurationField({ name, label, help, minutes, required = true }: { name: string; label: string; help?: string; minutes?: number; required?: boolean }) {
  const t = useTranslations("routines.continuity");
  const id = useId();
  const now = minutes === undefined ? null : inUnit(minutes);
  return <span>
    <label htmlFor={id}>{label}</label>
    <span className="duration-field">
      <input id={id} name={name} type="number" inputMode="numeric" min={0} max={527040} step={1} required={required} defaultValue={now?.value} aria-describedby={help ? `${id}-help` : undefined} />
      <select name={`${name}_unit`} aria-label={t("unit", { field: label })} defaultValue={now?.unit ?? "hour"}>
        {(Object.keys(UNITS) as Unit[]).map((u) => <option key={u} value={u}>{t(`units.${u}`)}</option>)}
      </select>
    </span>
    {help ? <span id={`${id}-help`} className="text-sm text-muted">{help}</span> : null}
  </span>;
}
