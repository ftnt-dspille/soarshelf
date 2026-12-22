"""The base-URL fields (ARM endpoint URL, authority host): the defaults stay, a URL sends calls to a stub server."""

import importlib

import pytest

CONFIG = {'tenant_id': 'tenant-1', 'client_id': 'app', 'client_secret': 'secret-1',
          'WorkspaceSubscriptionId': 'sub-1', 'WorkspaceResourceGroup': 'rg-example', 'WorkspaceName': 'ws-example'}


@pytest.fixture
def conn(package):
    return importlib.import_module(package.__name__ + '.connections')


def test_defaults_unchanged_without_override_fields(conn):
    client = conn.SentinelClient(dict(CONFIG))
    assert (client.arm, client.authority) == ('https://management.azure.com', 'https://login.microsoftonline.com')
    blank = conn.SentinelClient({**CONFIG, 'resource': '', 'authority_host': ''})
    assert (blank.arm, blank.authority) == (client.arm, client.authority)
    assert conn.ARM_SCOPE == 'https://management.azure.com/.default'


def test_operation_reaches_stub_server(package, stub):
    ops = importlib.import_module(package.__name__ + '.operations')
    stub.route('GET', r'/arm/subscriptions/.*/providers/Microsoft\.SecurityInsights/incidents', {'value': []})
    config = {**CONFIG, 'authority_host': stub.url + '/login', 'resource': stub.url + '/arm/'}
    assert ops.check_health(config) is True
    assert ('POST', '/login/tenant-1/oauth2/v2.0/token') in stub.paths()
    assert any(p.startswith('/arm/subscriptions/sub-1/') for _, p in stub.paths())


def test_error_from_stub_surfaces(package, stub):
    ops = importlib.import_module(package.__name__ + '.operations')
    stub.route('GET', r'/arm/.*', {'error': {'code': 'AuthorizationFailed', 'message': 'nope'}}, status=403)
    config = {**CONFIG, 'authority_host': stub.url, 'resource': stub.url + '/arm'}
    with pytest.raises(Exception, match='AuthorizationFailed'):
        ops.check_health(config)
