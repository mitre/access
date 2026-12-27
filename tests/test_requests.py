"""What a user asks for. The page asks core to give an agent a command, the plugin tells what an agent can run."""
import json
import re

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
OF_OTHERS = dict(paw='red-agent', ability_id='red-ability')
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


async def _names_of(core, address):
    """What a route says that it needs."""
    status, answer = await core.ask('POST', address, TEAM, data='{}')
    assert status == 400, (address, answer)
    return re.match('The request has to be JSON with ([a-z_, ]+)', answer['error'])[1].split(', ')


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

    @pytest.mark.parametrize('chosen, reason', [
        (dict(selectedAgentPaw='red-agent'), 'insufficient permissions'),
        (dict(selectedAbilityId='red-ability'), 'Choose an ability'),
        (dict(selectedAgentPaw='blue-linux-agent'), 'cannot run this ability'),
        (dict(selectedAgentPaw='missing-agent'), 'Agent not found'),
        (dict(selectedAbilityId='missing-ability'), 'Choose an ability'),
        (dict(selectedObfuscator='nobody has this'), 'obfuscator must be one of'),
        (dict(selectedObfuscator=''), 'obfuscator must be one of'),
        (dict(selectedObfuscator=None), 'There was an error executing the ability'),
        (dict(selectedAbilityId='with-variables'), 'cannot run this ability'),
    ], ids=['agent-of-other-access', 'ability-of-other-access', 'agent-without-executor', 'agent-not-found', 'ability-not-found',
            'obfuscator-not-found', 'obfuscator-empty', 'no-obfuscator', 'value-missing'])
    async def test_page_says_why_no_agent_gets_a_command(self, core, chosen, reason):
        _, (message,), state, _ = await _use_page(core, 'execute', showRunModal=True, **chosen)
        assert reason in message and state['showRunModal']
        assert not any((await _links(core)).values())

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

    async def test_every_route_answers_a_name_that_nobody_has(self, core):
        """Each route of the plugin tells the caller, instead of failing, when one of the names in the request is unknown. The answer is the same
        for a name that is not available to the caller."""
        asked, wrong = [], []
        for method, address in core.routes():
            assert (await core.ask(method, address, TEAM, json=KNOWN))[0] == 200, address
            for name in await _names_of(core, address):
                answers = []
                for value in ('nobody has this', OF_OTHERS[name]):
                    asked.append((address, name, value))
                    answers.append(await core.ask(method, address, TEAM, json=dict(KNOWN, **{name: value})))
                if answers[0] != answers[1] or answers[0][0] != 404 or not answers[0][1]['error']:
                    wrong.append((address, name, answers))
        assert len(asked) >= 6
        assert wrong == []

    async def test_every_route_says_what_is_wrong_with_a_request(self, core):
        """Each route answers with a reason, and with the status of an error, when it cannot read or do what is asked."""
        unreadable = ['', 'text', '"paw"', '1', 'null', '[]', '{}', b'\xff']
        bodies = [json.dumps({name: value for name, value in KNOWN.items() if name != left_out}) for left_out in KNOWN]
        bodies += [json.dumps(dict(KNOWN, **{name: value})) for name in KNOWN for value in (None, 1, [], {})]
        bodies += [json.dumps(dict(KNOWN, paw=paw)) for paw in await _links(core)]
        wrong = []
        for method, address in core.routes():
            names = await _names_of(core, address)
            for body in unreadable + bodies:
                status, answer = await core.ask(method, address, TEAM, data=body)
                reason = answer.get('error') if isinstance(answer, dict) else None
                if bool(reason) != (400 <= status < 500) or status >= 500 or (body in unreadable and (status != 400 or not all(name in reason for name in names))):
                    wrong.append((address, body, status, answer))
        assert len(core.routes()) >= 2
        assert wrong == []

    async def test_the_reason_names_what_a_route_needs(self, core):
        """The names that a route says it has to have are the ones without which it refuses a request."""
        said, needed = {}, {}
        for method, address in core.routes():
            said[address] = await _names_of(core, address)
            without = {left_out: {name: value for name, value in KNOWN.items() if name != left_out} for left_out in KNOWN}
            needed[address] = [name for name, body in without.items() if (await core.ask(method, address, TEAM, json=body))[0] == 400]
        assert len(needed) >= 2
        assert said == needed
