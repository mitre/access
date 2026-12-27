"""What the page tells the user, above all what became of a request. Runs the methods of the page with node."""
import base64
import re

from .pages import PAGE, needs_node, run_methods


@needs_node
async def test_page_says_that_a_request_failed():
    """Finds the methods that ask the server itself."""
    asking = {name: method['shown'] for name, method in (await run_methods(refuses=True)).items() if method['asked']}

    assert len(asking) >= 4
    assert [name for name, shown in asking.items() if not shown] == []


@needs_node
async def test_page_says_nothing_failed_when_the_server_answered():
    """Also when the answer no longer holds what the user has selected."""
    selected = re.findall(r"^\s+(selected\w+): '", PAGE.read_text(encoding='utf-8'), re.M)
    asking = {name: method['shown'] for name, method in (await run_methods(state=dict.fromkeys(selected, 'gone'))).items() if method['asked']}

    assert len(selected) >= 5 and len(asking) >= 4
    assert {name: shown for name, shown in asking.items() if 'There was an error' in ''.join(shown)} == {}


@needs_node
async def test_page_lets_go_of_an_agent_that_is_gone():
    """It says so once, because the next refresh has no agent to look for."""
    after = (await run_methods(state=dict(selectedAgentPaw='gone'), only='refreshAgents'))['refreshAgents']
    assert (after['shown'], after['state']['selectedAgentPaw']) == (['The agent gone is no longer there'], '')


@needs_node
async def test_page_says_that_an_ability_runs_or_misses_a_value():
    for facts, message in (([], 'Executed ability'), ([dict(trait='host.name', value='')], 'Fact values cannot be empty!')):
        assert (await run_methods(state=dict(facts=facts), only='execute'))['execute']['shown'] == [message]


@needs_node
async def test_page_lists_the_techniques_and_abilities_of_the_chosen_tactic():
    abilities = [dict(ability_id=name, name=name, tactic=tactic, technique_id='T1', technique_name='Technique one')
                 for name, tactic in (('of the tactic', 'discovery'), ('of another', 'collection'))]
    state = dict(filteredAbilities=abilities, selectedTactic='discovery', selectedTechnique='T1')
    texts = (await run_methods(state=state, only='searchForAbility'))['searchForAbility']['texts']
    assert texts.count('T1 | Technique one') == 1
    assert [text for text in texts if text in ('of the tactic', 'of another')] == ['of the tactic']


@needs_node
async def test_a_choice_keeps_the_kind_of_every_value():
    """A text that becomes a list breaks the next use of its field. Runs each method and compares what the page knows before and after."""
    ability = dict(ability_id='x', name='x', tactic='x', technique_id='x', executors=[dict(command='#{a.b}', platform='x')])
    kept = dict(abilities=[ability], filteredAbilities=[ability], searchQuery='x')
    start = {}
    for name, method in (await run_methods(state=kept, input='x')).items():
        for field, value in method['state'].items():
            start.setdefault(field, type(value))
            assert type(value) is start[field] or value is None, f'{name} makes {field} a {type(value).__name__}'
    assert len(start) >= 15


@needs_node
async def test_two_quick_presses_send_a_request_once():
    """Finds the methods that change something on the server. After the answer, also after a refusal, the next press sends again."""
    for refuses in (False, True):
        ran = await run_methods(calls=[2, 1], refuses=refuses)
        sent = {name: len([address for kind, address in method['asked'] if kind != 'GET']) for name, method in ran.items()}
        assert {name: number for name, number in sent.items() if number} == {'execute': 2}
    assert '@click="execute()" :disabled="isExecuting"' in PAGE.read_text(encoding='utf-8')


@needs_node
async def test_page_starts_again_when_the_server_answers():
    """A server that is away is named once, until it has answered again. When the page is left, it asks for nothing more."""
    async def open_page(rounds):
        return (await run_methods(only='initPage', rounds=rounds))['initPage']

    answered, late = await open_page('.'), await open_page('xxx.')
    assert (answered['shown'], len(late['shown'])) == ([], 1)
    assert len(answered['asked']) == len({path for _, path in answered['asked']}) >= 3, 'once for each list'
    assert late['asked'][-len(answered['asked']):] == answered['asked'], 'it asks for every list again'

    slow = (await run_methods(only='initPage', rounds='.' * 40, isLate=True))['initPage']
    assert len(slow['asked']) > len(answered['asked']) and slow['twice'] == 0, 'an older answer could lack the agent that somebody has chosen since'

    away = await open_page('.xxx.xx.')
    assert away['shown'] == ['There was an error refreshing the page'] * 2
    assert len(away['asked']) == len(answered['asked']) + 7


@needs_node
async def test_the_last_choice_counts():
    """Somebody presses one thing and then another, and the answer about the first comes last. Runs each method."""
    pressed = [dict(id=name, paw=name, command=base64.b64encode(name.encode()).decode()) for name in ('first', 'second')]
    in_order, late = [await run_methods(inputs=pressed, isLate=is_late) for is_late in (False, True)]
    assert late['showOutput']['state']['outputCommand'] == 'second'
    assert [name for name, method in in_order.items() if method['state'] != late[name]['state']] == []
