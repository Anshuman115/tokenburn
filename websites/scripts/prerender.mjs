import {readFileSync, rmSync, writeFileSync} from 'node:fs';
import {render} from '../.prerender/server.js';

const page = new URL('../dist/index.html', import.meta.url);
writeFileSync(page, readFileSync(page, 'utf8').replace('<!--app-->', () => render()));
rmSync(new URL('../.prerender', import.meta.url), {recursive: true});
