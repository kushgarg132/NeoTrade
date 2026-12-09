import React, { useEffect, useId, useRef, useState } from 'react';
import { Search, Loader2 } from 'lucide-react';
import { Link } from 'react-router-dom';
import { matchPages } from '../../utils/pages';
import { useAuth } from '../../context/AuthContext';
import api, { endpoints } from '../../utils/api';
import { cn } from '../../utils/cn';
import { StockIcon } from '../doc/Doc';
import { formatCurrency, formatSignedPercent } from '../../utils/formatters';

/**
 * Instrument lookup against the NSE master. Typeahead rather than blind
 * submit: the operator knows the company, not always the tradingsymbol, and
 * guessing wrong used to cost a full analysis round trip to find out.
 *
 * Keyboard-complete because a search you cannot drive from the keyboard is a
 * search you retype.
 */
const SmartSearch = ({ onSearch, isLoading, className, compact = false, autoFocus = false }) => {
  const uid = useId();
  const inputId = `instrument-search-${uid}`;
  const listId = `instrument-matches-${uid}`;
  const [query, setQuery] = useState('');
  const [matches, setMatches] = useState([]);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [searching, setSearching] = useState(false);
  const [quotes, setQuotes] = useState({});
  const quoteRequest = useRef(0);
  const boxRef = useRef(null);
  const inputRef = useRef(null);
  const isAdmin = useAuth().user?.role === 'admin';
  const pages = matchPages(query.trim(), isAdmin);

  // Cmd/Ctrl+K, or "/" outside a field, jumps here (the visible search: phones have none until opened).
  useEffect(() => {
    const onKey = (e) => {
      const t = e.target;
      const typing = t instanceof HTMLElement && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));
      if (((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') || (e.key === '/' && !typing && !e.metaKey && !e.ctrlKey)) {
        const el = document.querySelector('[data-search-input]');
        if (el !== inputRef.current || !el) return;
        e.preventDefault();
        window.dispatchEvent(new Event('search:open')); // Header focuses it, or opens the phone search
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  useEffect(() => {
    const term = query.trim();
    if (term.length < 2) {
      setMatches([]);
      setSearching(false);
      return undefined;
    }
    setSearching(true);
    let live = true; // an older query's reply must not overwrite the newer one
    const handle = setTimeout(async () => {
      try {
        const res = await api.get(endpoints.trading.instruments(term));
        if (!live) return;
        const top = res.data.slice(0, 7);
        setMatches(top);
        setActive(0);
        // Prices fill in when they arrive; typing never waits on them, and
        // a slower answer for an older query is dropped.
        const request = ++quoteRequest.current;
        if (top.length) {
          api
            .get(endpoints.marketQuotes(top.map((m) => m.tradingsymbol)))
            .then((q) => {
              if (request === quoteRequest.current) {
                setQuotes(Object.fromEntries(q.data.map((row) => [row.symbol, row])));
              }
            })
            .catch(() => {});
        }
      } catch {
        if (live) setMatches([]);
      } finally {
        if (live) setSearching(false);
      }
    }, 250);
    return () => { live = false; clearTimeout(handle); };
  }, [query]);

  useEffect(() => {
    const onClickAway = (event) => {
      if (boxRef.current && !boxRef.current.contains(event.target)) setOpen(false);
    };
    document.addEventListener('mousedown', onClickAway);
    return () => document.removeEventListener('mousedown', onClickAway);
  }, []);

  const choose = (symbol) => {
    setQuery('');
    setMatches([]);
    setOpen(false);
    onSearch(symbol);
  };

  const onKeyDown = (event) => {
    if (!open || matches.length === 0) {
      if (event.key === 'Enter' && query.trim()) choose(query.trim().toUpperCase());
      return;
    }
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      setActive((i) => (i + 1) % matches.length);
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      setActive((i) => (i - 1 + matches.length) % matches.length);
    } else if (event.key === 'Enter') {
      event.preventDefault();
      choose(matches[active].tradingsymbol);
    } else if (event.key === 'Escape') {
      setOpen(false);
    }
  };

  const showList = open && (matches.length > 0 || pages.length > 0 || (query.trim().length >= 2 && !searching));

  return (
    <div ref={boxRef} className={cn('relative', className)}>
      <label htmlFor={inputId} className={cn('field-label block mb-1.5', compact && 'sr-only')}>
        Scrip enquiry
      </label>
      <div className="flex items-center gap-2 border-b-2 border-[var(--border)] focus-within:border-[var(--accent)] transition-colors">
        {isLoading || searching ? (
          <Loader2 className="w-4 h-4 shrink-0 text-[var(--accent)] animate-spin" />
        ) : (
          <Search className="w-4 h-4 shrink-0 text-[var(--text-muted)]" />
        )}
        <input
          id={inputId}
          ref={inputRef}
          data-search-input
          autoFocus={autoFocus}
          type="text"
          role="combobox"
          aria-expanded={showList}
          aria-controls={listId}
          aria-autocomplete="list"
          autoComplete="off"
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setOpen(true);
          }}
          onFocus={() => setOpen(true)}
          onKeyDown={onKeyDown}
          placeholder="Company or symbol"
          disabled={isLoading}
          className={cn('w-full bg-transparent border-0 text-base focus:outline-none focus:ring-0 disabled:opacity-50', compact ? 'py-1.5 text-sm' : 'py-2.5')}
        />
      </div>

      {showList && (
        <ul
          id={listId}
          role="listbox"
          className={cn('absolute z-[35] mt-px sheet max-h-72 overflow-y-auto', compact ? 'right-0 w-[min(20rem,calc(100vw-1.5rem))]' : 'left-0 right-0')}
        >
          {matches.length === 0 && pages.length === 0 ? (
            <li className="px-3 py-3 text-sm text-[var(--text-muted)]">
              No scrip matches “{query.trim()}”.
            </li>
          ) : (
            matches.map((match, index) => (
              <li key={match.instrument_token} role="option" aria-selected={index === active}>
                <button
                  type="button"
                  onMouseEnter={() => setActive(index)}
                  onClick={() => choose(match.tradingsymbol)}
                  className={cn(
                    'w-full text-left px-3 py-2.5 flex items-center justify-between gap-3 border-b border-[var(--border)] last:border-b-0',
                    index === active ? 'bg-[var(--accent-soft)]' : 'bg-transparent'
                  )}
                >
                  <span className="figure-md text-sm shrink-0 inline-flex items-center gap-1.5">
                    <StockIcon symbol={match.tradingsymbol} />
                    {match.tradingsymbol}
                  </span>
                  <span className="text-xs text-[var(--text-muted)] truncate text-right flex-1 min-w-0">
                    {match.name}
                  </span>
                  {quotes[match.tradingsymbol] && (
                    <span className="shrink-0 text-right">
                      <span className="figure-md text-xs block">{formatCurrency(quotes[match.tradingsymbol].price)}</span>
                      <span
                        className={cn(
                          'figure-md text-[12px] block',
                          quotes[match.tradingsymbol].change_pct >= 0 ? 'text-up' : 'text-down'
                        )}
                      >
                        {formatSignedPercent(quotes[match.tradingsymbol].change_pct)}
                      </span>
                    </span>
                  )}
                </button>
              </li>
            ))
          )}
          {pages.length > 0 && (
            <li role="presentation">
              <p className="px-3 pt-2 pb-1 text-[12px] font-semibold uppercase tracking-wide text-[var(--text-muted)]">Pages</p>
              {pages.map((pg) => (
                <Link key={pg.path} to={pg.path} onClick={() => { setQuery(''); setOpen(false); }}
                      className="block px-3 min-h-11 flex items-center text-sm hover:bg-[var(--accent-soft)]">{pg.label}</Link>
              ))}
            </li>
          )}
        </ul>
      )}
    </div>
  );
};

export default SmartSearch;
