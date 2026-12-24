import {useEffect, useRef} from 'react';
import {Copy} from './Copy';
import {Lookup} from './Lookup';
import facts from './facts.json';
import {VIEWS, type View, lines, money, piles, total} from './sample';
import {LIMITS, SCENES, VIEW_AT} from './scenes';
import {play} from './scroll';
import {DMG, REPO} from './site';

const NOTES = [
  {title: 'Every repo.', text: 'Click one and the whole screen follows it.'},
  {title: 'Every model.', text: 'Priced at API rates, so you can compare them fairly.'},
  {title: 'Every account.', text: 'Work and home stay apart, with what’s left of each limit beside them.'},
];

const goTo = (view: View) => {
  const section = document.getElementById('day')!;
  const top = section.getBoundingClientRect().top + scrollY + VIEW_AT[view] * section.querySelector('.pin')!.clientHeight;
  scrollTo({top, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'});
};
const height = (screens: number) => ({height: `${screens * 100}svh`});

export function App() {
  const read = useRef<HTMLSpanElement>(null);
  useEffect(() => play(SCENES, (share) => { read.current!.style.transform = `scaleX(${share})`; }), []);
  return (
    <>
      <header>
        <a className="name" href="#dashboard"><img src="/icon.png" width="26" height="26" alt="" />Tokenburn</a>
        <nav aria-label="Main"><a className="wide" href="#yours">What it reads</a><a className="wide" href="#questions">Questions</a><a className="wide" href={REPO}>GitHub</a><a className="button" href="#get">Get it</a></nav>
        <span ref={read} className="read" aria-hidden="true" />
      </header>
      <main>
        <section id="dashboard" style={height(SCENES.dashboard.screens)}>
          <div className="pin">
            <div className="glow" data-part="glow" aria-hidden="true" />
            <div className="hero" data-part="hero">
              <h1>See where your AI money goes.</h1>
              <div>
                <p>A free Mac menu bar app that adds up every repo, model and account, and shows what’s left of each plan.</p>
                <Copy />
                <p className="or">Paste it in Terminal, or <a href={DMG}>download the app</a>.</p>
              </div>
              <p className="hint">Made-up numbers<span>. Move across the line to see a day.</span></p>
            </div>
            <picture data-part="picture">
              <source media="(min-width: 900px)" srcSet="/shots/dashboard.webp" />
              <img src="/shots/dashboard-small.webp" width="4320" height="2880" fetchPriority="high" alt="The Tokenburn dashboard: cost by repo, a curve of the last 30 days, models, accounts with what is left of each limit, and time of day" />
            </picture>
            <svg className="chart" data-part="chart" aria-hidden="true">
              <defs>
                <linearGradient id="along"><stop stopColor="var(--orange)" /><stop offset=".5" stopColor="var(--blue)" /><stop offset="1" stopColor="var(--green)" /></linearGradient>
                <linearGradient id="fall" x2="0" y2="1"><stop stopColor="var(--blue)" stopOpacity=".34" /><stop offset="1" stopColor="var(--blue)" stopOpacity="0" /></linearGradient>
                <clipPath id="shown"><rect y="-50%" width="0" height="200%" /></clipPath>
              </defs>
              <g clipPath="url(#shown)"><path stroke="url(#along)" /><path fill="url(#fall)" /></g>
            </svg>
            <div className="mark" data-part="mark" aria-hidden="true" />
            <p className="reading" data-part="reading" aria-hidden="true"><b data-part="amount">$0</b><span data-part="when" /></p>
            <div className="dim" data-part="dim" />
            <p className="whole" data-part="whole">Your last 30 days, on one screen. These numbers are made up.</p>
            {NOTES.map((note, i) => (
              <div key={note.title} className={i === 1 ? 'note left' : 'note'} data-part="note"><h2>{note.title}</h2><p>{note.text}</p></div>
            ))}
          </div>
        </section>

        <section id="day" style={height(SCENES.day.screens)}>
          <div className="pin">
            <div className="reel" data-part="reel">
              <div className="wheel">
                {lines.map((line, i) => <p key={i} data-part="row"><span>{line.prompt}</span><span>{money(line.cost)}</span></p>)}
              </div>
              <div className="sum"><b data-part="sum">{money(lines[0].cost)}</b><p>so far today, on a made-up day</p></div>
            </div>
            <div className="sorted" data-part="sorted">
              <div>
                <h2>{VIEWS.map((view) => <span key={view} data-part="title">By {view}.</span>)}</h2>
                <p>The same {lines.length} prompts and the same {money(total)}, added up three ways.</p>
              </div>
              <div className="picks" role="group" aria-label="Add up by">
                {VIEWS.map((view) => <button key={view} data-part="pick" type="button" onClick={() => goTo(view)}>{view}</button>)}
              </div>
            </div>
            {VIEWS.map((view) => piles[view].map((pile) => (
              <p key={view + pile.name} className="label" data-part={`label-${view}`}><b>{money(pile.cost)}</b><span>{pile.name}</span></p>
            )))}
            {lines.map((line, i) => (
              <div key={i} className={`block ${line.model.startsWith('gpt') ? 'gpt' : line.model.split('-')[1]}`} data-part="block" aria-hidden="true"><span>{line.prompt}</span><span>{money(line.cost)}</span></div>
            ))}
          </div>
        </section>

        <section id="limits" style={height(SCENES.limits.screens)}>
          <div className="pin">
            <div className="strip" data-part="strip" aria-hidden="true"><i data-part="seat" /><span>$51</span><span>$6/h</span><span>18%</span><span className="clock">Thu 24 Dec 19:04</span></div>
            <h2 className="before" data-part="before">Three little bars in your menu bar.</h2>
            <div className="after" data-part="after">
              <h2>Know before it stops you.</h2>
              <p>One bar for each limit. Tokenburn tells you when one is on course to run out early, and when it’s back.</p>
            </div>
            {LIMITS.map((limit) => <div key={limit.name} className="tube" data-part="tube" aria-hidden="true"><i data-part="fill" /></div>)}
            {LIMITS.map((limit) => <p key={limit.name} className="limit" data-part="limit"><b data-part="share">{limit.from}%</b><span>{limit.name}</span><small>{limit.limit}</small></p>)}
            <div className="notice" data-part="notice">
              <img src="/icon.png" width="40" height="40" alt="" />
              <p><b>Claude, work: on course to run out early</b>5 hours. At this speed it runs out in 39m, but it resets in 2h 6m.</p>
            </div>
          </div>
        </section>

        <section className="shot">
          <h2>One click for the rest.</h2>
          <p>Each account, each limit and when it resets, without opening a browser.</p>
          <img src="/shots/panel.webp" width="2000" height="1353" loading="lazy" alt="The Tokenburn menu bar panel three times: closed, with one account open, and with today open" />
        </section>

        <section className="shot">
          <h2>Was the plan worth it?</h2>
          <p>Type what you pay. Tokenburn shows how many times that price you used, and how each limit went over the month.</p>
          <img className="framed" src="/shots/plans.webp" width="2000" height="1668" loading="lazy" alt="The Plans view for three accounts. The work account used 3.2 times the price of its plan, with a chart of how much was left of its 5 hour and weekly limits." />
        </section>

        <Lookup />

        <section id="questions" className="questions">
          <div>
            <h2>Nothing leaves your Mac.</h2>
            <p>No sign-up and no telemetry. A login only ever goes to its own provider, and Tokenburn never spends a saved reset.</p>
          </div>
          <div>
            <details>
              <summary>Is the cost what I pay?</summary>
              <p>No. It is what the same tokens would cost at API prices. Type what you pay for a plan, and Tokenburn shows how many times its price you used.</p>
            </details>
            <details>
              <summary>Will macOS warn me about it?</summary>
              <p>If you download it in a browser, yes. The app is not signed with an Apple certificate yet, so Apple has not checked it. Open it once, then go to System Settings, Privacy &amp; Security, and click Open Anyway. Installed with the Terminal line, it opens without a warning. You can <a href={`${REPO}/blob/main/install.sh`}>read the script</a> first.</p>
            </details>
            <details>
              <summary>Which Macs does it run on?</summary>
              <p>macOS 14 or later. It is built for Apple silicon and Intel, but has only been tested on Apple silicon.</p>
            </details>
            <details>
              <summary>Can I read the code?</summary>
              <p>All of it. It is <a href={REPO}>on GitHub</a> under the MIT licence.</p>
            </details>
            <details>
              <summary>Is this the other Tokenburn?</summary>
              <p>Probably not. Several projects use the name. This is the free Mac menu bar app and dashboard that follows every account, and it is not connected to the others.</p>
            </details>
          </div>
        </section>

        <section id="get" className="get">
          <div className="glow" aria-hidden="true" />
          <h2>Put it in your menu bar.</h2>
          <Copy />
          <p className="or">Or <a href={DMG}>download version {facts.version}</a>. Free, for macOS 14 or later.</p>
        </section>
      </main>
      <footer>
        <p>Tokenburn is free and open source. It is not made by or connected to Anthropic, OpenAI or any other provider.</p>
        <p><a href={REPO}>Source</a><a href={`${REPO}/blob/main/docs/comparison.md`}>How it compares</a><a href={`${REPO}/issues`}>Report a problem</a></p>
      </footer>
    </>
  );
}
