"""The plugin uses only addresses of the API, and each of them answers. Its own are below /api/v2/plugins/<name of the plugin>/.

Finds the files, the addresses in them and the routes by itself."""
import re
from pathlib import Path

from aiohttp.test_utils import make_mocked_request

PLUGIN = Path(__file__).resolve().parents[1]
API = '/api/v2/'
PLACE = f'{API}plugins/{PLUGIN.name}/'
PLACE_BEFORE = f'/plugin/{PLUGIN.name}/'
# A text that begins with a slash, and wherever it stands an address of the kinds that a program asks. In a text it can lack the slash.
ADDRESS = re.compile(r"""(?:(?<=['"`])(?:/(?=[A-Za-z])|(?=(?:api|plugin|file)/))|/(?=(?:api|plugins?|file)/))[^\s'"`?#)]+""")
FILLED_IN = re.compile(r"""\$\{[^{}]*\}|\bhttps?://[^/\s'"`]+""")
CALL = re.compile(r"""(?:\$api(?:\.(?P<method>\w+))?|\bfetch|\baxios(?:\.\w+)?|\brestRequest|\bapiV2)\(\s*""")
IS_NAMED = re.compile(r"""(['"`])/[^'"`]*\1\s*[,)]""")
METHODS = ('GET', 'POST', 'PUT', 'PATCH', 'DELETE')


def read_files():
    """{path: text} of each file of the plugin except the tests. What a page fills in while it runs is a 0, and so is a host."""
    found = {}
    for path in sorted(PLUGIN.rglob('*')):
        name = path.relative_to(PLUGIN)
        if path.is_file() and name.parts[0] != 'tests' and not any(part.startswith('.') or part == '__pycache__' for part in name.parts):
            try:
                found[str(name)] = FILLED_IN.sub('0', path.read_text(encoding='utf-8'))
            except UnicodeDecodeError:
                continue  # a program or a picture
    return found


def find_addresses(files):
    """[(file, method, address)]. The method is None where the text does not tell it."""
    found = []
    for file, text in files.items():
        methods = {call.end() + 1: call['method'] for call in CALL.finditer(text)}
        found += [(file, (methods.get(address.start()) or '').upper() or None, address[0]) for address in ADDRESS.finditer(text)]
    return found


async def is_served(core, method, address):
    return any([(await core.app.router.resolve(make_mocked_request(way, address))).http_exception is None for way in ([method] if method else METHODS)])


async def test_every_address_is_in_the_api_and_answers(core):
    found = find_addresses(read_files())
    assert len(found) >= 9
    assert [(file, method, address) for file, method, address in found if not (address.startswith(API) and await is_served(core, method, address))] == []


def test_an_address_is_found_behind_every_host():
    """Else the test above passes without having seen it."""
    for before in ('"', "'%s", '$server', '#{server}', '`${host}', 'localhost', 'http://caldera.example', '..'):
        for address in (PLACE, PLACE_BEFORE, '/api/rest', '/file/download'):
            assert [found for _, _, found in find_addresses({'a file': before + address})] == [address], before


def test_every_request_of_a_page_names_its_address():
    """In one text, else the test above cannot read it."""
    calls = [(file, text[call.start():call.end() + 80], IS_NAMED.match(text, call.end())) for file, text in read_files().items() for call in CALL.finditer(text)]
    assert len(calls) >= 2
    assert [(file, call) for file, call, is_named in calls if not is_named] == []


async def test_every_route_is_in_its_place_and_needs_a_login(core):
    routes = core.routes()
    assert len(routes) >= 2
    assert [address for _, address in routes if not address.startswith(PLACE)] == []
    for method, address in routes:
        for team in (None, 'nobody'):
            assert (await core.ask(method, address, team, json={}))[0] == 401, (method, address, team)


async def test_every_route_asks_for_the_login_itself(start_core):
    """Started without core's API, so that only the check of the plugin itself runs."""
    core = await start_core(has_api=False)
    for method, address in core.routes():
        answers = {team: (await core.ask(method, address, team, json={}))[0] for team in (None, 'nobody', *core.keys)}
        assert (answers.pop(None), answers.pop('nobody')) == (302, 302), (method, address)
        assert not {302, 401, 403, 404} & set(answers.values()), (method, address, answers)


async def test_nothing_answers_at_the_places_before(core):
    before = [(method, address.replace(PLACE, PLACE_BEFORE)) for method, address in core.routes()]
    for method, address in [*before, ('GET', PLACE_BEFORE + 'gui')]:
        assert (await core.ask(method, address, json={}))[0] == 404, (method, address)
