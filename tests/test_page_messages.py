"""The page tells the user what became of a request. Runs the methods of the page with node."""
import json
import os
import re
import shutil
import subprocess

import pytest

PAGE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'gui', 'views', 'access.vue')

# Stands in for the browser and the server. Prints each method of the page, whether it asked the server, and its messages.
RUN = r"""
const [page, answers, state] = process.argv.slice(1);
const script = require('fs').readFileSync(page, 'utf8').match(/<script>([\s\S]*?)<\/script>/)[1]
  .replace(/import\s*{([^}]*)}\s*from[^;]*;/g, (_, names) => `const {${names.replace(/ as /g, ': ')}} = imported;`)
  .replace('export default', 'return');
let asked, shown;
globalThis.document = { createTextNode: (text) => ({ text }) };
console.error = () => {};
process.on('unhandledRejection', () => {});
const imported = { toast: ({ message }) => shown.push(message.text ?? message) };
const component = new Function('imported', script)(new Proxy(imported, { get: (known, name) => known[name] ?? (() => '') }));
const ask = async () => { asked = true; if (answers === 'refuses') throw new Error('refused'); return { data: [] }; };
(async () => {
  const methods = {};
  for (const name of Object.keys(component.methods)) {
    asked = false; shown = [];
    const self = { ...component.data(), ...JSON.parse(state), $refs: {}, $api: { get: ask, post: ask, put: ask, patch: ask, delete: ask } };
    for (const [key, method] of Object.entries(component.methods)) self[key] = method.bind(self);
    try { await self[name]({ id: 'x', unique: 'x', command: '' }); } catch { /* a method that needs something else */ }
    await new Promise((done) => setTimeout(done));
    methods[name] = { asked, shown, agent: self.selectedAgentPaw };
  }
  console.log(JSON.stringify(methods));
})();
"""


def _run(server, **state):
    done = subprocess.run(['node', '-e', RUN, PAGE, server, json.dumps(state)], capture_output=True, text=True, timeout=60)
    assert done.stderr == ''
    return json.loads(done.stdout)


needs_node = pytest.mark.skipif(not shutil.which('node'), reason='needs node')


@needs_node
def test_page_says_that_a_request_failed():
    """Finds the methods that ask the server itself."""
    asking = {name: method['shown'] for name, method in _run('refuses').items() if method['asked']}

    assert len(asking) >= 4
    assert [name for name, shown in asking.items() if not shown] == []


@needs_node
def test_page_says_nothing_failed_when_the_server_answered():
    """Also when the answer no longer holds what the user has selected."""
    with open(PAGE, encoding='utf-8') as f:
        selected = re.findall(r"^\s+(selected\w+): '", f.read(), re.M)
    asking = {name: method['shown'] for name, method in _run('answers', **dict.fromkeys(selected, 'gone')).items() if method['asked']}

    assert len(selected) >= 5 and len(asking) >= 4
    assert {name: shown for name, shown in asking.items() if 'There was an error' in ''.join(shown)} == {}


@needs_node
def test_page_lets_go_of_an_agent_that_is_gone():
    """It says so once, because the next refresh has no agent to look for."""
    after = _run('answers', selectedAgentPaw='gone')['refreshAgents']
    assert (after['shown'], after['agent']) == (['The agent gone is no longer there'], '')


@needs_node
def test_page_says_that_an_ability_runs_or_misses_a_value():
    assert _run('answers')['execute']['shown'] == ['Executed ability']
    assert _run('answers', facts=[dict(trait='host.name', value='')])['execute']['shown'] == ['Fact values cannot be empty!']
