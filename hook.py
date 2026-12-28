from app.utility.base_world import BaseWorld
from plugins.access.app.access_api import AccessApi

name = 'Access'
description = 'A toolkit containing initial access throwing modules'
address = None
access = BaseWorld.Access.RED
# What Caldera can do with this plugin while the server runs
live = ('on', 'off', 'reload')


async def enable(services):
    """Add the two routes of the Access page to the server. services holds the services of Caldera by name."""
    access_api = AccessApi(services=services)
    app = services.get('app_svc').application
    app.router.add_route('POST', '/api/v2/plugins/access/abilities', access_api.abilities)
    app.router.add_route('POST', '/api/v2/plugins/access/executor', access_api.executor)
