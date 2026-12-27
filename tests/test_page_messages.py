"""What the page tells the user, above all what became of a request. Runs the methods of the page with node."""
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
