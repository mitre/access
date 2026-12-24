import json
import logging
import copy

from aiohttp import web
from aiohttp_jinja2 import template

from app.objects.c_operation import Operation
from app.objects.secondclass.c_fact import Fact
from app.service.auth_svc import for_all_public_methods, check_authorization


@for_all_public_methods(check_authorization)
class AccessApi:

    def __init__(self, services):
        self.data_svc = services.get('data_svc')
        self.rest_svc = services.get('rest_svc')
        self.auth_svc = services.get('auth_svc')

    @template('access.html')
    async def landing(self, request):
        search = dict(access=tuple(await self.auth_svc.get_permissions(request)))
        abilities = await self.data_svc.locate('abilities', match=search)
        tactics = sorted(list(set(a.tactic.lower() for a in abilities if a.tactic)))
        obfuscators = [o.display for o in await self.data_svc.locate('obfuscators')]
        return dict(agents=[a.display for a in await self.data_svc.locate('agents', match=search)],
                    abilities=[a.display for a in abilities], tactics=tactics, obfuscators=obfuscators)

    async def exploit(self, request):
        """Takes a JSON request {paw, ability_id, obfuscator, facts} -> tasks that agent with that ability,
        scoped to the caller's access groups (core skips agents/abilities outside them). The obfuscator is optional,
        without it the default of an operation is used; so are the facts, a list of {trait, value}. Answers 'complete'
        when links were created; otherwise 404 with one message, whether the agent or ability is missing, not available
        to the caller, or the agent has no executor for the ability."""
        data = await self._read(request, 'paw', 'ability_id', with_options=True)
        access = dict(access=tuple(await self.auth_svc.get_permissions(request)))
        links = await self.rest_svc.task_agent_with_ability(data['paw'], data['ability_id'], data['obfuscator'],
                                                            data['facts'], access=access)
        if not links:
            logging.getLogger('access_api').debug('exploit: nothing tasked for paw %s (out of scope or no executor)',
                                                  data['paw'])
            return web.json_response(dict(error='No agent and ability available to you matched this request, '
                                                'or the agent has no executor for it'), status=404)
        return web.json_response('complete')

    async def abilities(self, request):
        data = await self._read(request, 'paw')
        agent = await self._find(request, 'agents', paw=data['paw'])
        ability_search = dict(access=tuple(await self.auth_svc.get_permissions(request)))
        abilities = await self.data_svc.locate('abilities', match=ability_search)
        capable_abilities = await agent.capabilities(list(abilities))
        return web.json_response([a.display for a in capable_abilities])

    async def executor(self, request):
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
    async def _read(request, *names, with_options=False):
        """Takes a request and the names that its JSON has to hold -> their values, or raises 400. The options are the
        obfuscator and the facts."""
        try:
            data = await request.json()
            read = {name: data[name] for name in names}
            if with_options:
                read['obfuscator'] = data.get('obfuscator', Operation(name='').obfuscator)
                read['facts'] = [Fact(trait=f['trait'], value=f['value']) for f in data.get('facts', [])]
            return read
        except (ValueError, TypeError, KeyError):
            text = 'The request has to be JSON with %s' % ', '.join(names)
            if with_options:
                text += '. It can have an obfuscator, and facts: a list of objects with a trait and a value'
            raise web.HTTPBadRequest(text=json.dumps(dict(error=text)), content_type='application/json')

    async def _find(self, request, kind, **name):
        """Takes 'agents' or 'abilities' and the id of one -> that object, or raises 404 when it is missing or not
        available to the caller."""
        found = await self.data_svc.locate(kind, match=dict(access=tuple(await self.auth_svc.get_permissions(request)), **name))
        if not found:
            raise web.HTTPNotFound(text=json.dumps(dict(error=f'None of the {kind} available to you matched this request')),
                                   content_type='application/json')
        return found[0]
