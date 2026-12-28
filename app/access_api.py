import json
import copy

from aiohttp import web

from app.service.auth_svc import for_all_public_methods, check_authorization


@for_all_public_methods(check_authorization)
class AccessApi:
    """The routes of the Access page: which abilities an agent can run, and with which executor. The decorator checks the login for each public method."""

    def __init__(self, services):
        """Keep the services that the routes need.

        :param services: services of Caldera by name; data_svc and auth_svc are used
        """
        self.data_svc = services.get('data_svc')
        self.auth_svc = services.get('auth_svc')

    async def abilities(self, request):
        """Answer with the abilities that one agent can run, out of those that the caller may see.

        :param request: its JSON has the paw of the agent
        :return: JSON list of abilities
        :raises HTTPBadRequest: if the JSON has no paw
        :raises HTTPNotFound: if the caller has no such agent
        """
        data = await self._read(request, 'paw')
        agent = await self._find(request, 'agents', paw=data['paw'])
        ability_search = dict(access=tuple(await self.auth_svc.get_permissions(request)))
        abilities = await self.data_svc.locate('abilities', match=ability_search)
        capable_abilities = await agent.capabilities(list(abilities))
        return web.json_response([a.display for a in capable_abilities])

    async def executor(self, request):
        """Answer with an ability that has only the executor which the agent prefers. The stored ability keeps all of them.

        :param request: its JSON has the paw of the agent and the ability_id
        :return: JSON of the ability, or an error with status 404 if the agent has no executor for it
        :raises HTTPBadRequest: if the JSON lacks one of the two
        :raises HTTPNotFound: if the caller has no such agent or ability
        """
        data = await self._read(request, 'paw', 'ability_id')
        agent = await self._find(request, 'agents', paw=data['paw'])
        ability = await self._find(request, 'abilities', ability_id=data['ability_id'])
        executor = await agent.get_preferred_executor(ability)
        if not executor:
            return web.json_response(dict(error='Executor not found for ability'), status=404)
        trimmed_ability = copy.deepcopy(ability)
        trimmed_ability.remove_all_executors()
        trimmed_ability.add_executor(executor)
        return web.json_response(trimmed_ability.display)

    @staticmethod
    async def _read(request, *names):
        """Takes a request and the names that its JSON has to hold -> their values, or raises 400."""
        try:
            data = await request.json()
            return {name: data[name] for name in names}
        except (ValueError, TypeError, KeyError):
            text = 'The request has to be JSON with %s' % ', '.join(names)
            raise web.HTTPBadRequest(text=json.dumps(dict(error=text)), content_type='application/json')

    async def _find(self, request, kind, **name):
        """Takes 'agents' or 'abilities' and the id of one -> that object, or raises 404 when it is missing or not
        available to the caller."""
        found = await self.data_svc.locate(kind, match=dict(access=tuple(await self.auth_svc.get_permissions(request)), **name))
        if not found:
            raise web.HTTPNotFound(text=json.dumps(dict(error=f'None of the {kind} available to you matched this request')),
                                   content_type='application/json')
        return found[0]
