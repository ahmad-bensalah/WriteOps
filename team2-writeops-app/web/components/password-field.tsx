"use client";

// A password input with a "show / hide" button (the eye icon).

import { Eye, EyeOff } from "lucide-react";
import { useState, type InputHTMLAttributes } from "react";

import { inputClass } from "@/components/ui";

export function PasswordField({ label, id, extra, ...rest }:
  InputHTMLAttributes<HTMLInputElement> & { label: string; id: string; extra?: React.ReactNode; ref?: React.Ref<HTMLInputElement> }) {
  const [shown, setShown] = useState(false);
  return (
    <div className="space-y-1.5">
      <div className="flex items-baseline justify-between">
        <label htmlFor={id} className="block text-sm font-medium text-ink">{label}</label>
        {extra}
      </div>
      <div className="relative">
        <input id={id} {...rest} type={shown ? "text" : "password"} className={`${inputClass} pr-11`} />
        <button type="button" onClick={() => setShown((s) => !s)}
                aria-label={shown ? "Hide password" : "Show password"}
                className="absolute inset-y-0 right-0 grid w-11 place-items-center text-ink-3 hover:text-ink">
          {shown ? <EyeOff className="h-4 w-4" aria-hidden /> : <Eye className="h-4 w-4" aria-hidden />}
        </button>
      </div>
    </div>
  );
}
