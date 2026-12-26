"""Core with its API and this plugin turned on, in a folder of its own. Core loads the plugin and checks the login."""
import shutil
from pathlib import Path
from unittest.mock import AsyncMock

from aiohttp import web

from app.api.rest_api import RestApi
from app.api.v2 import make_app, request_size_middleware
from app.api.v2.security import pass_option_middleware
from app.objects.c_plugin import Plugin
from app.service.app_svc import AppService
from app.service.auth_svc import HEADER_API_KEY, AuthService
from app.service.contact_svc import ContactService
from app.service.data_svc import DataService
from app.service.event_svc import EventService
from app.service.file_svc import FileSvc
from app.service.knowledge_svc import KnowledgeService
from app.service.learning_svc import LearningService
from app.service.planning_svc import PlanningService
from app.service.rest_svc import RestService
from app.utility.base_service import BaseService
from app.utility.base_world import BaseWorld
from server import init_swagger_documentation

PLUGIN = Path(__file__).resolve().parents[1]
SETTINGS = dict(main='default', agents='agents', payloads='payloads')  # the files in the folder conf of core
SERVICES = (DataService, KnowledgeService, ContactService, PlanningService, RestService, AuthService, FileSvc, LearningService, EventService)
TEAMS = ('red', 'blue')


class Core:

    async def start(self, aiohttp_client, monkeypatch, folder, has_api=True):
        monkeypatch.setattr(BaseService, '_services', {})
        monkeypatch.setattr(BaseWorld, '_app_configuration', {})
        monkeypatch.setattr(EventService, 'fire_event', AsyncMock())
        for name, file in SETTINGS.items():
            BaseWorld.apply_config(name, BaseWorld.strip_yml(PLUGIN.parents[1] / 'conf' / f'{file}.yml')[0])
        self.keys = {team: BaseWorld.get_config('api_key_' + team) for team in TEAMS}
        settings = dict(BaseWorld.get_config(), plugins=[PLUGIN.name], exfil_dir='exfil', reports_dir='reports')
        BaseWorld.apply_config('main', settings, apply_hash=True)
        shutil.copytree(PLUGIN, folder / 'plugins' / PLUGIN.name, ignore=shutil.ignore_patterns('.git', 'tests'))
        (folder / 'static').mkdir()
        for kind in (PLUGIN.parents[1] / 'data').iterdir():
            if kind.is_dir():
                (folder / 'data' / kind.name).mkdir(parents=True)
        monkeypatch.chdir(folder)

        self.app = web.Application(middlewares=[pass_option_middleware, request_size_middleware])
        app_svc = AppService(self.app)
        for service in SERVICES:
            service()
        self.services = app_svc.get_services()
        plugin, application = Plugin(name=PLUGIN.name), web.Application()
        assert plugin.load_plugin()
        for hook in (plugin.enable, plugin.expand):
            await app_svc.run_plugin_hook(hook, application)
        assert plugin.enabled and not plugin.error, plugin.error
        await app_svc.plugin_routes.swap(plugin.name, application)
        await RestApi(self.services).enable()
        await self.services['auth_svc'].apply(self.app, settings['users'])
        await self.services['auth_svc'].set_login_handlers(self.services)
        if has_api:
            app_svc.register_subapp('/api/v2', make_app(self.services))
        init_swagger_documentation(self.app)
        self.client = await aiohttp_client(self.app)
        return self

    def routes(self):
        """-> [(method, address)] of what the plugin answers."""
        return sorted({(route.method, route.resource.canonical) for route in self.services['app_svc'].plugin_routes})

    async def ask(self, method, path, team='red', headers=None, **options):
        """-> The status and the answer to a user of this team, or without a team to somebody without a login. The key of any other team is wrong."""
        headers = {**(headers or {}), **({HEADER_API_KEY: self.keys.get(team, 'wrong')} if team else {})}
        async with self.client.request(method, path, headers=headers, allow_redirects=False, **options) as answer:
            return answer.status, await (answer.json() if answer.content_type == 'application/json' else answer.text())
