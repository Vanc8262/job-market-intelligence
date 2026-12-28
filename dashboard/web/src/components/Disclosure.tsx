import { useId, useRef, useState, type KeyboardEvent, type ReactNode } from "react";

/**
 * A button that opens a panel in place. Escape, from the button or the panel, closes it and
 * returns focus to the button.
 */
export function Disclosure({
  label,
  openLabel = label,
  children,
}: {
  label: ReactNode;
  openLabel?: ReactNode;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const panelId = useId();

  function onKeyDown(event: KeyboardEvent) {
    if (event.key !== "Escape" || !open) return;
    event.stopPropagation();
    setOpen(false);
    button.current?.focus();
  }

  return (
    <div className={open ? "disclosure disclosure--open" : "disclosure"} onKeyDown={onKeyDown}>
      <button
        ref={button}
        type="button"
        className="btn"
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        onClick={() => {
          // Safari does not focus a clicked button, and Escape is heard from the focus.
          button.current?.focus();
          setOpen(!open);
        }}
      >
        {open ? openLabel : label}
      </button>
      {open && (
        <div id={panelId} className="disclosure-panel">
          {children}
        </div>
      )}
    </div>
  );
}
