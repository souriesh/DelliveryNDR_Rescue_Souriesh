"use client";

import { useEffect, useState } from "react";
import { FIELD } from "@/components/ui";

/** Searches a moment after the typing stops. */
export function SearchBox({
  label,
  bare,
  value,
  onSearch,
}: {
  label: string;
  bare?: boolean;
  value: string;
  onSearch: (value: string) => void;
}) {
  const [text, setText] = useState(value);
  useEffect(() => {
    if (text.trim() === value) return;
    const timer = setTimeout(() => onSearch(text.trim()), 400);
    return () => clearTimeout(timer);
  });
  return (
    <label className="block">
      <span className={bare ? "sr-only" : ""}>{label}</span>
      <input
        type="search"
        value={text}
        maxLength={64}
        autoFocus={!!value}
        onChange={(event) => setText(event.target.value)}
        placeholder={bare ? label : "All or part of the number"}
        className={bare ? FIELD : `mt-1 ${FIELD}`}
      />
    </label>
  );
}

export function Filter({
  label,
  bare,
  value,
  options,
  onChange,
}: {
  label: string;
  bare?: boolean;
  value: string | null;
  options: [string, string][];
  onChange: (value: string) => void;
}) {
  return (
    <label className="block">
      <span className={bare ? "sr-only" : ""}>{label}</span>
      <select value={value ?? ""} onChange={(event) => onChange(event.target.value)} className={bare ? FIELD : `mt-1 ${FIELD}`}>
        <option value="">{bare ? label : "All"}</option>
        {options.map(([option, text]) => (
          <option key={option} value={option}>
            {text}
          </option>
        ))}
      </select>
    </label>
  );
}
