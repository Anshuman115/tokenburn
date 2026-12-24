// Everything the site states about the app is read from the repo, so the two cannot disagree.
import {readFileSync, writeFileSync} from 'node:fs';

const root = new URL('../../', import.meta.url);
const readme = readFileSync(new URL('README.md', root), 'utf8');
const list = (kind) => {
  const found = readme.match(new RegExp(`<summary><b>(\\d+) ${kind}</b>.*?</summary>\\s*(.*?)\\.?\\s*</details>`, 's'));
  const names = found[2].split(', ').map((name) => name.trim());
  if (names.length !== Number(found[1])) throw new Error(`README says ${found[1]} ${kind}, but lists ${names.length}`);
  return names;
};
const version = readFileSync(new URL('menubar/Info.plist', root), 'utf8').match(/CFBundleShortVersionString<\/key>\s*<string>([^<]+)/)[1];
const tools = list('tools'), plans = list('plans and balances');
writeFileSync(new URL('../src/facts.json', import.meta.url), JSON.stringify({version, tools, plans}, null, 1));
console.log(`facts: version ${version}, ${tools.length} tools, ${plans.length} plans`);
