"""The page of the plugin without a browser: node runs its methods."""
import asyncio
import json
import shutil
from pathlib import Path

import pytest

PAGE = Path(__file__).resolve().parents[1] / 'gui' / 'views' / 'access.vue'

# Stands in for the browser. Asks the server at `address`; without one each request is refused or gets an empty list.
# Prints for each method that ran what it asked, its messages, what the page knows afterwards and the texts that it then shows.
RUN = r"""
const { page, state, only, input, refuses, address, headers } = JSON.parse(process.argv[1]);
const text = require('fs').readFileSync(page, 'utf8'), template = text.match(/<template lang="pug">([\s\S]*)<\/template>/)[1];
const script = text.match(/<script>([\s\S]*?)<\/script>/)[1]
  .replace(/import\s*{([^}]*)}\s*from[^;]*;/g, (_, names) => `const {${names.replace(/ as /g, ': ')}} = imported;`)
  .replace('export default', 'return');
let asked, shown, waiting = 0;
globalThis.document = { createTextNode: (text) => ({ text }) };
console.error = () => {};
process.on('unhandledRejection', () => {});
const imported = { toast: ({ message }) => shown.push(message.text ?? message), b64DecodeUnicode: (text) => Buffer.from(text, 'base64').toString() };
const component = new Function('imported', script)(new Proxy(imported, { get: (known, name) => known[name] ?? (() => '') }));
const answer = async (method, path, body) => {
  if (refuses) throw new Error('refused');
  if (!address) return { data: [] };
  const response = await fetch(address + path, { method, headers, body: JSON.stringify(body) });
  const data = await response.json();
  if (!response.ok) throw Object.assign(new Error('refused'), { response: { data } });
  return { data };
};
const ask = (method) => async (path, body) => {
  asked.push([method, path]);
  waiting++;
  try { return await answer(method, path, body); } finally { waiting--; }
};
const $api = Object.fromEntries(['get', 'post', 'put', 'patch', 'delete'].map((method) => [method, ask(method.toUpperCase())]));
// The value of each v-text, and in a loop one for each entry. One that needs more than that is left out.
const LOOP = /v-for="\(?(\w+)[^"]*? (?:of|in) ([^"]*)"(?:(?!v-for=)[\s\S])*?v-text="([^"]*)"/g;
const read = (code, self, entry = {}) => {
  try { return [new Function('self', 'entry', `with (self) with (entry) return ${code};`)(self, entry)]; } catch { return []; }
};
const readTexts = (self) => [
  ...[...template.matchAll(/v-text="([^"]*)"/g)].flatMap(([, code]) => read(code, self)),
  ...[...template.matchAll(LOOP)].flatMap(([, name, list, code]) => read(list, self).flat().flatMap((entry) => read(code, self, { [name]: entry }))),
];
(async () => {
  const methods = {};
  for (const name of only ? [only] : Object.keys(component.methods)) {
    asked = []; shown = [];
    const self = { ...component.data(), ...state, $refs: {}, $api };
    for (const [key, method] of Object.entries(component.methods)) self[key] = method.bind(self);
    try { await self[name](input ?? { id: 'x', paw: 'x', command: '' }); } catch { /* a method that needs something else */ }
    do await new Promise((done) => setTimeout(done)); while (waiting);
    methods[name] = { asked, shown, texts: readTexts(self), state: Object.fromEntries(Object.keys(component.data()).map((key) => [key, self[key]])) };
  }
  console.log(JSON.stringify(methods));
})();
"""

needs_node = pytest.mark.skipif(not shutil.which('node'), reason='needs node')


async def run_methods(**options):
    """Takes the options of RUN -> {name of a method: dict(asked, shown, texts, state)}"""
    process = await asyncio.create_subprocess_exec('node', '-e', RUN, json.dumps(dict(options, page=str(PAGE))),
                                                   stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    output, errors = await asyncio.wait_for(process.communicate(), timeout=60)
    assert errors == b'', errors.decode()
    return json.loads(output)
