import { useEffect, useRef, type ReactNode } from "react";
import { ChevronDown, X, type LucideIcon } from "lucide-react";

interface DropProps<T extends string> {
  items: readonly T[];
  value: T;
  set: (item: T) => void;
  label: string;
  icon?: LucideIcon;
}
export function Drop<T extends string>({
  items,
  value,
  set,
  label,
  icon: Icon,
}: DropProps<T>) {
  return (
    <label className="drop">
      {Icon && <Icon size={17} />}
      <span>{value}</span>
      <ChevronDown size={15} />
      <select
        aria-label={label}
        value={value}
        onChange={(e) => set(items[e.currentTarget.selectedIndex])}
      >
        {items.map((x) => (
          <option key={x}>{x}</option>
        ))}
      </select>
    </label>
  );
}

interface IconButtonProps {
  title: string;
  onClick: () => void;
  children: ReactNode;
  active?: boolean;
  disabled?: boolean;
}
export function IconButton({
  title,
  onClick,
  children,
  active,
  disabled,
}: IconButtonProps) {
  return (
    <button
      className={"icon " + (active ? "active" : "")}
      title={title}
      disabled={disabled}
      aria-pressed={active}
      aria-label={title}
      onClick={onClick}
    >
      {children}
    </button>
  );
}

interface ModalProps {
  close: () => void;
  children: ReactNode;
  wide?: boolean;
  label: string;
}
export function Modal({ close, children, wide = false, label }: ModalProps) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current!;
    const previous = document.body.style.overflow;
    el.showModal();
    document.body.style.overflow = "hidden";
    return () => {
      el.close();
      document.body.style.overflow = previous;
    };
  }, []);
  return (
    <dialog
      aria-label={label}
      className={wide ? "drawer" : ""}
      ref={ref}
      onCancel={close}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
    >
      <div className="inside">
        <div className="close">
          <IconButton title="Close" onClick={close}>
            <X />
          </IconButton>
        </div>
        {children}
      </div>
    </dialog>
  );
}
