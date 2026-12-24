import {useState} from 'react';
import {INSTALL} from './site';

export function Copy() {
  const [said, say] = useState('Copy');
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(INSTALL);
      say('Copied');
    } catch {
      say('Select it');
    }
    setTimeout(() => say('Copy'), 2000);
  };
  return (
    <div className="copy">
      <code tabIndex={0} aria-label="Install line for Terminal">{INSTALL}</code>
      <button type="button" onClick={copy} aria-live="polite">{said}</button>
    </div>
  );
}
