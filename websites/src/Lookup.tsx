import {useMemo, useState} from 'react';
import facts from './facts.json';

const NAMES = [...new Set([...facts.tools, ...facts.plans])].sort((a, b) => a.localeCompare(b));
const TOOLS = new Set(facts.tools), PLANS = new Set(facts.plans);
const TRY = ['Claude', 'Codex', 'Cursor', 'Copilot', 'Gemini'];

export function Lookup() {
  const [asked, ask] = useState(''), word = asked.trim().toLowerCase();
  const hits = useMemo(() => {
    const found = word ? NAMES.filter((name) => name.toLowerCase().includes(word)) : [];
    return found.sort((a, b) => Number(b.toLowerCase().startsWith(word)) - Number(a.toLowerCase().startsWith(word)));
  }, [word]);
  return (
    <section id="yours" className="lookup">
      <h2>Does it read yours?</h2>
      <p>{facts.tools.length} tools for tokens and cost. {facts.plans.length} plans and balances for what’s left.</p>
      <label htmlFor="ask">Type a tool or a plan</label>
      <input id="ask" type="search" value={asked} onChange={(event) => ask(event.target.value)} placeholder="Cursor" autoComplete="off" spellCheck={false} />
      <div className="slip" aria-live="polite">
        {word && (hits.length ? (
          <ul key={hits.slice(0, 4).join()}>
            {hits.slice(0, 4).map((name) => (
              <li key={name}><b>{name}</b><span>{TOOLS.has(name) && 'tokens and cost'}{TOOLS.has(name) && PLANS.has(name) && ', '}{PLANS.has(name) && 'what’s left'}</span></li>
            ))}
            {hits.length > 4 && <li><span>and {hits.length - 4} more</span></li>}
          </ul>
        ) : <ul key="none"><li><b>Not yet.</b><span>Adding one takes a single file.</span></li></ul>)}
        {!word && <p>Or try {TRY.map((name) => <button key={name} type="button" onClick={() => ask(name)}>{name}</button>)}</p>}
      </div>
      <p className="names" aria-hidden="true">
        {NAMES.map((name) => <span key={name} className={!word ? '' : name.toLowerCase().includes(word) ? 'hit' : 'miss'}>{name} </span>)}
      </p>
    </section>
  );
}
