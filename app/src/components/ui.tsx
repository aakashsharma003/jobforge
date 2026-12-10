import { Loader2, X } from "lucide-react";
import {
  createContext, useCallback, useContext, useEffect, useId, useRef, useState,
  type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from "react";
import { createPortal } from "react-dom";
import type { Tone } from "../lib/format";

const cx = (...c: unknown[]) => c.filter(Boolean).join(" ");
export { cx };

// ---- Button -------------------------------------------------------------------------------------------------------
type Variant = "primary" | "secondary" | "ghost" | "danger" | "ok";
const VARIANTS: Record<Variant, string> = {
  primary: "bg-ink text-bg font-semibold hover:bg-[#272c37] shadow-[0_8px_20px_-10px_rgba(19,22,29,.6)]",
  secondary: "bg-panel text-ink font-semibold border border-line hover:border-line-2 hover:bg-white card-shadow",
  ghost: "text-dim font-medium hover:text-ink hover:bg-panel-2",
  danger: "bg-tint-rose text-bad font-semibold border border-bad/25 hover:bg-[#f6d2ce]",
  ok: "bg-ok text-white font-semibold hover:brightness-110 shadow-[0_8px_20px_-10px_rgba(19,128,91,.7)]",
};

export function Button({ variant = "secondary", size = "md", loading, icon, children, className, disabled, ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "sm" | "md" | "lg"; loading?: boolean; icon?: ReactNode }) {
  const sizes = { sm: "h-8 px-3 text-[13px] gap-1.5", md: "h-9 px-3.5 text-sm gap-2", lg: "h-11 px-5 text-[15px] gap-2" };
  return (
    <button
      type="button"
      {...rest}
      disabled={disabled || loading}
      className={cx("inline-flex items-center justify-center rounded-[10px] transition select-none",
        "disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer whitespace-nowrap", sizes[size], VARIANTS[variant], className)}
    >
      {loading ? <Loader2 className="size-4 animate-spin" /> : icon}
      {children}
    </button>
  );
}

// ---- Card, Badge, Stat --------------------------------------------------------------------------------------------
export function Card({ children, className, title, action, pad = true }:
  { children: ReactNode; className?: string; title?: ReactNode; action?: ReactNode; pad?: boolean }) {
  return (
    <section className={cx("rounded-2xl border border-line bg-panel card-shadow", className)}>
      {(title || action) && (
        <header className="flex items-center justify-between gap-3 px-5 pt-4">
          <h2 className="eyebrow">{title}</h2>
          {action}
        </header>
      )}
      <div className={cx(pad && "p-5", (title || action) && pad && "pt-3")}>{children}</div>
    </section>
  );
}

const TONES: Record<Tone, string> = {
  neutral: "bg-panel-2 text-dim border-line",
  brand: "bg-tint-violet text-brand border-brand/20",
  ok: "bg-tint-green text-ok border-ok/20",
  warn: "bg-tint-yellow text-warn border-warn/25",
  bad: "bg-tint-rose text-bad border-bad/20",
  info: "bg-tint-blue text-brand-2 border-brand-2/20",
};

export function Badge({ tone = "neutral", children, className, dot }:
  { tone?: Tone; children: ReactNode; className?: string; dot?: boolean }) {
  return (
    <span className={cx("inline-flex items-center gap-1.5 rounded-md border px-1.5 py-0.5 text-[11.5px] font-medium capitalize leading-4",
      TONES[tone], className)}>
      {dot && <span className="size-1.5 rounded-full bg-current" />}
      {children}
    </span>
  );
}

export function Score({ value }: { value: number | null | undefined }) {
  if (value == null) return <span className="text-faint">–</span>;
  const color = value >= 75 ? "#13805b" : value >= 55 ? "#e2531d" : value >= 40 ? "#c98710" : "#c43a33";
  return (
    <span className="relative inline-grid size-9 place-items-center" title={`Fit score ${value} / 100`}>
      <svg viewBox="0 0 36 36" className="absolute inset-0 -rotate-90">
        <circle cx="18" cy="18" r="15" fill="none" stroke="#e4e7ed" strokeWidth="3" />
        <circle cx="18" cy="18" r="15" fill="none" stroke={color} strokeWidth="3" strokeLinecap="round"
          strokeDasharray={`${(value / 100) * 94.2} 94.2`} />
      </svg>
      <span className="num text-[11px] font-semibold">{value}</span>
    </span>
  );
}

export function Stat({ label, value, hint, icon, tone = "brand", onClick }:
  { label: string; value: ReactNode; hint?: ReactNode; icon?: ReactNode; tone?: Tone; onClick?: () => void }) {
  const tile: Record<Tone, string> = {
    brand: "bg-tint-violet border-[#f8d3c0]", ok: "bg-tint-green border-[#bfe5d1]", warn: "bg-tint-yellow border-[#f0dca6]",
    bad: "bg-tint-rose border-[#f2c9c4]", info: "bg-tint-blue border-[#c9d8f1]", neutral: "bg-tint-peach border-[#bfe1e3]" };
  const chip: Record<Tone, string> = { brand: "bg-brand text-white", ok: "bg-ok text-white", warn: "bg-[#c98710] text-white",
    bad: "bg-bad text-white", info: "bg-brand-2 text-white", neutral: "bg-accent text-white" };
  const Tag = onClick ? "button" : "div";
  return (
    <Tag onClick={onClick} className={cx("rounded-2xl border p-4 text-left transition", tile[tone],
      onClick && "cursor-pointer hover:-translate-y-0.5 hover:shadow-[0_14px_30px_-20px_rgba(19,22,29,.45)]")}>
      {icon && <span className={cx("grid size-7 place-items-center rounded-lg", chip[tone])}>{icon}</span>}
      <div className="num mt-3 text-[30px] font-semibold leading-none">{value}</div>
      <div className="mt-2 text-[13px] font-semibold">{label}</div>
      {hint && <div className="mt-0.5 font-mono text-[11px] uppercase tracking-wider text-faint">{hint}</div>}
    </Tag>
  );
}

// ---- Form controls ------------------------------------------------------------------------------------------------
const width = (c?: string) => (c && /(^|\s)(w-|flex-1)/.test(c) ? "" : "w-full");
const field = "rounded-[10px] border border-line bg-white px-3 text-sm text-ink placeholder:text-faint " +
  "transition focus:border-ink/50 focus:outline-none focus:ring-4 focus:ring-ink/5 disabled:opacity-60";

export function Input({ className, ...rest }: InputHTMLAttributes<HTMLInputElement>) {
  return <input {...rest} className={cx(field, width(className), "h-9", className)} />;
}

export function Textarea({ className, ...rest }: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea {...rest} className={cx(field, width(className), "py-2 leading-relaxed", className)} />;
}

export function Select({ className, children, ...rest }: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select {...rest} className={cx(field, width(className), "h-9 cursor-pointer pr-8", className)}>{children}</select>;
}

export function Labeled({ label, hint, children }: { label: ReactNode; hint?: ReactNode; children: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-[13px] font-semibold text-ink">{label}</span>
      {children}
      {hint && <span className="mt-1.5 block text-[12px] text-faint">{hint}</span>}
    </label>
  );
}

export function Toggle({ checked, onChange, label, hint }:
  { checked: boolean; onChange: (v: boolean) => void; label: ReactNode; hint?: ReactNode }) {
  const id = useId();
  return (
    <div className="flex items-start justify-between gap-6">
      <label htmlFor={id} className="cursor-pointer">
        <span className="block text-sm font-semibold">{label}</span>
        {hint && <span className="mt-0.5 block text-[12px] text-faint">{hint}</span>}
      </label>
      <button id={id} role="switch" aria-checked={checked} onClick={() => onChange(!checked)}
        className={cx("relative mt-0.5 h-6 w-11 shrink-0 cursor-pointer rounded-full transition",
          checked ? "bg-ink" : "bg-[#cdd2db]")}>
        <span className={cx("absolute top-0.5 size-5 rounded-full bg-white shadow transition-all", checked ? "left-[22px]" : "left-0.5")} />
      </button>
    </div>
  );
}

/** A bare on/off switch (for tables and lists, where the label sits elsewhere). */
export function Switch({ checked, onChange, label, disabled }:
  { checked: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <button role="switch" aria-checked={checked} aria-label={label} title={label} disabled={disabled}
      onClick={() => onChange(!checked)}
      className={cx("relative h-[22px] w-10 shrink-0 cursor-pointer rounded-full transition disabled:opacity-50",
        checked ? "bg-ok" : "bg-[#cdd2db]")}>
      <span className={cx("absolute top-[3px] size-4 rounded-full bg-white shadow transition-all", checked ? "left-[21px]" : "left-[3px]")} />
    </button>
  );
}

export function Segmented<T extends string>({ value, options, onChange }:
  { value: T; options: { value: T; label: ReactNode }[]; onChange: (v: T) => void }) {
  return (
    <div role="radiogroup" className="inline-flex rounded-[10px] border border-line bg-panel-2 p-0.5">
      {options.map((o) => (
        <button key={o.value} role="radio" aria-checked={value === o.value} onClick={() => onChange(o.value)}
          className={cx("h-8 cursor-pointer rounded-lg px-3 text-[13px] font-semibold transition",
            value === o.value ? "bg-white text-ink shadow-[0_1px_2px_rgba(19,22,29,.12),0_0_0_1px_#dde1e8]" : "text-dim hover:text-ink")}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

// ---- Overlays -----------------------------------------------------------------------------------------------------
function useEscape(onClose: () => void, active: boolean) {
  useEffect(() => {
    if (!active) return;
    const h = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [onClose, active]);
}

export function Modal({ open, onClose, title, children, footer, wide, dismissable = true }:
  { open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; footer?: ReactNode; wide?: boolean;
    dismissable?: boolean }) {
  useEscape(onClose, open && dismissable);
  if (!open) return null;
  // Rendered on <body>: an animated page around it would otherwise trap `position: fixed` inside the page.
  return createPortal(
    <div className="fixed inset-0 z-50 grid place-items-center bg-[#13161d]/30 p-6 backdrop-blur-[3px]"
      onMouseDown={(e) => dismissable && e.target === e.currentTarget && onClose()}>
      <div role="dialog" aria-modal="true"
        className={cx("anim-rise flex max-h-[88vh] w-full flex-col rounded-2xl border border-line bg-panel shadow-[0_30px_80px_-30px_rgba(19,22,29,.45)]",
          wide ? "max-w-5xl" : "max-w-lg")}>
        <header className="flex items-center justify-between border-b border-line px-5 py-3.5">
          <h3 className="serif text-[20px] font-medium">{title}</h3>
          {dismissable && (
            <button aria-label="Close" onClick={onClose} className="cursor-pointer rounded-md p-1 text-dim hover:bg-panel-2 hover:text-ink">
              <X className="size-4" />
            </button>
          )}
        </header>
        <div className="min-h-0 flex-1 overflow-auto p-5">{children}</div>
        {footer && <footer className="flex justify-end gap-2 border-t border-line px-5 py-3.5">{footer}</footer>}
      </div>
    </div>,
    document.body,
  );
}

export function Drawer({ open, onClose, title, children, footer }:
  { open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; footer?: ReactNode }) {
  useEscape(onClose, open);
  return createPortal(
    <div className={cx("fixed inset-0 z-40 transition", open ? "pointer-events-auto" : "pointer-events-none")}>
      <div onClick={onClose} className={cx("absolute inset-0 bg-[#13161d]/25 transition-opacity", open ? "opacity-100" : "opacity-0")} />
      <aside role="dialog" aria-modal="true"
        className={cx("absolute right-0 top-0 flex h-full w-[min(620px,92vw)] flex-col border-l border-line bg-panel shadow-[-30px_0_80px_-40px_rgba(19,22,29,.45)] transition-transform duration-200",
          open ? "translate-x-0" : "invisible translate-x-full shadow-none")}>
        <header className="flex items-start justify-between gap-4 border-b border-line px-6 py-4">
          <div className="min-w-0 flex-1">{title}</div>
          <button aria-label="Close" onClick={onClose} className="cursor-pointer rounded-md p-1 text-dim hover:bg-panel-2 hover:text-ink">
            <X className="size-4" />
          </button>
        </header>
        <div className="min-h-0 flex-1 overflow-auto px-6 py-5">{open && children}</div>
        {footer && <footer className="flex flex-wrap justify-end gap-2 border-t border-line px-6 py-3.5">{footer}</footer>}
      </aside>
    </div>,
    document.body,
  );
}

// ---- Feedback -----------------------------------------------------------------------------------------------------
export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cx("size-4 animate-spin text-dim", className)} />;
}

export function Empty({ icon, title, children, action }:
  { icon?: ReactNode; title: ReactNode; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-14 text-center">
      {icon && <div className="mb-3 grid size-12 place-items-center rounded-2xl border border-line bg-well text-dim">{icon}</div>}
      <div className="serif text-[19px] font-medium">{title}</div>
      {children && <div className="mt-1 max-w-md text-[13px] text-faint">{children}</div>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function Notice({ tone = "warn", children, action }: { tone?: Tone; children: ReactNode; action?: ReactNode }) {
  return (
    <div className={cx("flex items-center justify-between gap-4 rounded-xl border px-4 py-3 text-[13px] font-medium", TONES[tone])}>
      <div className="min-w-0 normal-case">{children}</div>
      {action}
    </div>
  );
}

/** "The hunt is *on.*" → serif with the starred part in italics. */
export function Serif({ text }: { text: string }) {
  return <>{text.split(/(\*[^*]+\*)/).map((part, i) =>
    part.startsWith("*") ? <em key={i} className="font-normal italic">{part.slice(1, -1)}</em> : part)}</>;
}

export function PageHeader({ title, eyebrow, subtitle, actions }:
  { title: ReactNode; eyebrow?: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-7 flex flex-wrap items-end justify-between gap-4">
      <div className="max-w-3xl">
        {eyebrow && <div className="eyebrow mb-2">{eyebrow}</div>}
        <h1 className="serif text-[40px] font-medium leading-[1.05]">{typeof title === "string" ? <Serif text={title} /> : title}</h1>
        {subtitle && <p className="mt-2.5 text-[15px] leading-relaxed text-dim">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

// ---- Toasts -------------------------------------------------------------------------------------------------------
interface ToastItem { id: number; text: string; tone: string }
const ToastContext = createContext<(text: string, tone?: string) => void>(() => {});

export function ToastProvider({ children }: { children: (push: (text: string, tone?: string) => void) => ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const n = useRef(0);
  const push = useCallback((text: string, tone = "neutral") => {
    const id = ++n.current;
    setItems((all) => [...all.slice(-3), { id, text, tone }]);
    setTimeout(() => setItems((all) => all.filter((t) => t.id !== id)), 4200);
  }, []);
  const colors: Record<string, string> = { ok: "border-l-ok", bad: "border-l-bad", warn: "border-l-warn", neutral: "border-l-ink" };
  return (
    <ToastContext.Provider value={push}>
      {children(push)}
      <div aria-live="polite" className="pointer-events-none fixed bottom-5 right-5 z-[60] flex flex-col gap-2">
        {items.map((t) => (
          <div key={t.id} className={cx("anim-rise pointer-events-auto max-w-sm rounded-xl border border-line border-l-4 bg-panel px-4 py-3 text-[13px] font-medium shadow-[0_18px_40px_-20px_rgba(19,22,29,.5)]",
            colors[t.tone] ?? colors.neutral)}>
            {t.text}
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export const useToast = () => useContext(ToastContext);
