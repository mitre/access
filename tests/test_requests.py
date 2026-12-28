"""What a user asks for. The page asks core to give an agent a command, the plugin tells what an agent can run."""
import json

import pytest

pytest.importorskip('app.service.rest_svc', reason='needs Caldera around the plugin')

from app.objects.c_ability import Ability  # noqa: E402
from app.objects.c_agent import Agent  # noqa: E402
from app.objects.c_obfuscator import Obfuscator  # noqa: E402
from app.objects.secondclass.c_executor import Executor  # noqa: E402
from app.service.auth_svc import HEADER_API_KEY  # noqa: E402
from app.utility.base_world import BaseWorld  # noqa: E402
from plugins.access.tests.pages import needs_node, run_methods  # noqa: E402

TEAM = 'blue'
KNOWN = dict(paw='blue-agent', ability_id='blue-ability')
CHOSEN = dict(selectedAgentPaw=KNOWN['paw'], selectedAbilityId=KNOWN['ability_id'], selectedObfuscator='plain-text')  # on the page
FACTS = {'host.user.name': 'user', 'remote.host.port': '8443'}


@pytest.fixture
async def core(core):
    """With agents and abilities of each team."""
    objects = [Obfuscator(name='plain-text', description='plain text', module='app.obfuscators.plain_text'),
               Obfuscator(name='base64', description='base64', module='app.obfuscators.base64_basic'),
               Agent(paw='blue-agent', group='blue', platform='windows', executors=['psh']),
               Agent(paw='red-agent', group='red', platform='windows', executors=['psh']),
               Agent(paw='blue-linux-agent', group='blue', platform='linux', executors=['sh'])]
    for ability_id, access, command in (('blue-ability', BaseWorld.Access.BLUE, 'whoami'), ('red-ability', BaseWorld.Access.RED, 'hostname'),
                                        ('with-variables', BaseWorld.Access.BLUE, ' '.join('#{%s}' % trait for trait in FACTS))):
        executors = [Executor(name='psh', platform='windows', command=command), Executor(name='cmd', platform='windows', command='ver')]
        objects.append(Ability(ability_id=ability_id, name=ability_id, access=access, executors=executors))
    for item in objects:
        await core.services['data_svc'].store(item)
    return core


async def _links(core):
    return {agent.paw: agent.links for agent in await core.services['data_svc'].locate('agents')}


async def _use_page(core, method, given=None, **state):
    """A method of the page asks core as a user of TEAM -> the address, the messages, what the page knows afterwards and what it shows."""
    done, = (await run_methods(only=method, input=given, state=dict(CHOSEN, **state), address=str(core.client.make_url('')).rstrip('/'),
                               headers={HEADER_API_KEY: core.keys[TEAM], 'Content-Type': 'application/json'})).values()
    return done['asked'], done['shown'], done['state'], done['texts']


@needs_node
class TestPage:

    async def test_agent_gets_the_command_and_the_page_shows_its_output(self, core):
        asked, shown, state, _ = await _use_page(core, 'execute', showRunModal=True)
        assert (asked, shown) == ([['POST', '/api/v2/agents/blue-agent/links'], ['GET', '/api/v2/agents']], ['Executed ability'])
        assert not state['showRunModal']
        links = await _links(core)
        assert {paw: len(of_agent) for paw, of_agent in links.items()} == {'blue-agent': 1, 'red-agent': 0, 'blue-linux-agent': 0}
        link, = links['blue-agent']
        listed, = state['links']
        asked, shown, state, texts = await _use_page(core, 'showOutput', listed)
        assert (asked, shown) == ([['GET', f'/api/v2/agents/blue-agent/links/{link.id}/result']], [])
        assert (state['outputCommand'], state['outputResult'], state['showOutputModal']) == ('whoami', '', True)
        assert {'[ no output to show ]', '[ no errors to show ]'} < {*texts}
        output = dict(stdout='blue\\user', stderr='no such option', exit_code='0')
        core.services['file_svc'].write_result_file(link.id, BaseWorld.encode_string(json.dumps(output)))
        _, shown, state, texts = await _use_page(core, 'showOutput', listed)
        assert (shown, state['outputResult']) == ([], output)
        assert {'whoami', output['stdout'], output['stderr']} < {*texts}

    async def test_the_facts_fill_in_the_command(self, core):
        """The page asks for a value for each variable. The command gets it, and the agent keeps it."""
        _, _, state, _ = await _use_page(core, 'selectAbility', 'with-variables', abilities=(await core.ask('GET', '/api/v2/abilities', TEAM))[1])
        assert [fact['trait'] for fact in state['facts']] == [*FACTS]
        _, shown, *_ = await _use_page(core, 'execute', selectedAbilityId=state['selectedAbilityId'],
                                       facts=[dict(fact, value=FACTS[fact['trait']]) for fact in state['facts']])
        assert shown == ['Executed ability']
        agent, = await core.services['data_svc'].locate('agents', match=dict(paw=KNOWN['paw']))
        link, = agent.links
        assert BaseWorld.decode_bytes(link.command) == ' '.join(FACTS.values())
        assert {fact.trait: fact.value for fact in await agent.all_facts()} == FACTS

    async def test_the_chosen_obfuscator_is_used(self, core):
        for name in ('plain-text', 'base64'):
            assert (await _use_page(core, 'execute', selectedObfuscator=name))[1] == ['Executed ability']
        plain, other = (BaseWorld.decode_bytes(link.command) for link in (await _links(core))[KNOWN['paw']])
        assert plain == 'whoami' and plain not in other


class TestRoutes:

    async def test_a_user_gets_what_an_agent_can_run(self, core):
        """Of the abilities that are available to the user."""
        for paw, expected in (('blue-agent', ['blue-ability', 'with-variables']), ('blue-linux-agent', [])):
            status, abilities = await core.ask('POST', '/api/v2/plugins/access/abilities', TEAM, json=dict(paw=paw))
            assert (status, sorted(ability['ability_id'] for ability in abilities)) == (200, expected)
        status, ability = await core.ask('POST', '/api/v2/plugins/access/executor', TEAM, json=KNOWN)
        assert (status, ability['ability_id'], [executor['command'] for executor in ability['executors']]) == (200, KNOWN['ability_id'], ['whoami'])
        stored, = await core.services['data_svc'].locate('abilities', match=dict(ability_id=KNOWN['ability_id']))
        assert [executor.command for executor in stored.executors] == ['whoami', 'ver']
