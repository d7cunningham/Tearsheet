import { type FormEvent, type KeyboardEvent, type ReactNode, useEffect, useId, useRef, useState } from "react";

import { type Listing, searchCompanies } from "../api";

const PAUSE = 150;

interface Props {
  label: string;
  className: string;
  placeholder: string;
  /** Called with a ticker, or with what was typed if the list doesn't have it. */
  onSubmit: (ticker: string) => void;
  /** Whether clicking a suggestion submits it, rather than only filling it in. */
  direct?: boolean;
  /** Put after the box in the same form. The label is then visible too. */
  children?: ReactNode;
}

interface Found {
  text: string;
  rows: Listing[];
}

/** A box that finds a company by its name or ticker, and forgives typing mistakes. */
export function CompanySearch({ label, className, placeholder, onSubmit, direct = false, children }: Props) {
  const list = useId();
  const [text, setText] = useState("");
  const [found, setFound] = useState<Found>({ text: "", rows: [] });
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const typed = useRef("");
  const wanted = text.trim();

  useEffect(() => {
    if (!open || !wanted) return;
    const request = new AbortController();
    const timer = setTimeout(() => {
      // Without suggestions, a ticker can still be typed in full.
      searchCompanies(wanted, request.signal)
        .then((rows) => {
          setFound({ text: wanted, rows });
          setActive(0);
        })
        .catch(() => undefined);
    }, PAUSE);
    return () => {
      clearTimeout(timer);
      request.abort();
    };
  }, [open, wanted]);

  const rows = open && wanted ? found.rows : [];
  const choice = rows[active];

  function change(value: string) {
    typed.current = value.trim();
    setText(value);
    setOpen(value.trim() !== "");
  }

  function send(ticker: string) {
    change(direct ? "" : ticker);
    setOpen(false);
    onSubmit(ticker);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!wanted) return;
    if (choice && found.text === wanted) return send(choice.ticker);
    // Enter was pressed before the suggestions for this text were there.
    const latest = await searchCompanies(wanted).catch(() => []);
    if (typed.current !== wanted) return;
    const best = latest[0];
    if (best && !best.sure) {
      // Only similar to what was typed, so let the user confirm it.
      setFound({ text: wanted, rows: latest });
      setActive(0);
      setOpen(true);
      return;
    }
    send(best?.ticker ?? wanted);
  }

  function move(event: KeyboardEvent) {
    if (event.key === "Escape") setOpen(false);
    if (!rows.length || (event.key !== "ArrowDown" && event.key !== "ArrowUp")) return;
    event.preventDefault();
    setActive((active + (event.key === "ArrowDown" ? 1 : rows.length - 1)) % rows.length);
  }

  const box = (
    <span className="finder">
      <input
        role="combobox"
        aria-label={label}
        aria-autocomplete="list"
        aria-expanded={rows.length > 0}
        aria-controls={list}
        aria-activedescendant={choice && `${list}-${active}`}
        value={text}
        onChange={(event) => change(event.target.value)}
        onKeyDown={move}
        onBlur={() => setOpen(false)}
        placeholder={placeholder}
        autoComplete="off"
        spellCheck={false}
      />
      {rows.length > 0 && (
        <ul id={list} role="listbox" aria-label="Companies">
          {rows.map((row, i) => (
            <li
              key={row.ticker}
              id={`${list}-${i}`}
              role="option"
              aria-selected={i === active}
              // Pressing a mouse button would otherwise close the list before the click.
              onMouseDown={(event) => event.preventDefault()}
              onMouseEnter={() => setActive(i)}
              onClick={(event) => {
                event.preventDefault();
                if (direct) return send(row.ticker);
                change(row.ticker);
                setOpen(false);
              }}
            >
              <strong>{row.ticker}</strong>
              <span>{row.name}</span>
            </li>
          ))}
        </ul>
      )}
    </span>
  );

  return (
    <form className={className} role="search" aria-label={label} onSubmit={(event) => void submit(event)}>
      {children ? (
        <div className="field">
          <span aria-hidden="true">{label}</span>
          {box}
        </div>
      ) : (
        box
      )}
      {children}
    </form>
  );
}
