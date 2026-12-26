import functools
from importlib import import_module

import pytest


@pytest.fixture
def start_core(aiohttp_client, monkeypatch, tmp_path):
    """Starts Core.start() of core.py. The other tests here need no Caldera around the plugin."""
    pytest.importorskip('app.service.app_svc', reason='needs Caldera around the plugin')
    return functools.partial(import_module('plugins.access.tests.core').Core().start, aiohttp_client, monkeypatch, tmp_path)


@pytest.fixture
async def core(start_core):
    return await start_core()
