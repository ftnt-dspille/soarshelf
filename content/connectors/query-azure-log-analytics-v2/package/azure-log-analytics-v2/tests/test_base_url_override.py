"""The endpoint fields (authority, management, Log Analytics): empty keeps the real hosts, a URL goes to a stub."""

import importlib

import pytest

CONFIG = {'tenant_id': 'tenant-1', 'client_id': 'app', 'client_secret': 'secret-1',
          'subscription_id': 'sub-1', 'resource_group_name': 'rg-example', 'workspace_name': 'ws-example'}


@pytest.fixture
def conn(package):
    return importlib.import_module(package.__name__ + '.connections')


def test_defaults_unchanged_without_override_fields(conn):
    client = conn.AzureClient(dict(CONFIG))
    assert client.authority == 'https://login.microsoftonline.com'
    assert client.hosts == {'management': 'https://management.azure.com', 'loganalytics': 'https://api.loganalytics.io'}
    blank = conn.AzureClient({**CONFIG, 'authority_host': '', 'management_host': ' ', 'loganalytics_host': None})
    assert (blank.authority, blank.hosts) == (client.authority, client.hosts)
    assert conn.MANAGEMENT_SCOPE == 'https://management.azure.com/.default'
    assert conn.LOGANALYTICS_SCOPE == 'https://api.loganalytics.io/.default'


def test_operation_reaches_stub_server(package, stub):
    ops = importlib.import_module(package.__name__ + '.operations')
    stub.route('GET', r'/arm/subscriptions/.*/savedSearches', {'value': [{'id': 's1'}]})
    config = {**CONFIG, 'authority_host': stub.url + '/login', 'management_host': stub.url + '/arm/',
              'loganalytics_host': stub.url + '/la'}
    assert ops.operations['list_saved_searches'](config, {})['count'] == 1
    assert ('POST', '/login/tenant-1/oauth2/v2.0/token') in stub.paths()
    assert any(p.startswith('/arm/subscriptions/sub-1/') for _, p in stub.paths())


def test_error_from_stub_surfaces(package, stub):
    ops = importlib.import_module(package.__name__ + '.operations')
    stub.route('GET', r'/arm/.*', {'error': {'code': 'ResourceNotFound', 'message': 'nope'}}, status=404)
    config = {**CONFIG, 'authority_host': stub.url, 'management_host': stub.url + '/arm'}
    with pytest.raises(Exception, match='ResourceNotFound'):
        ops.operations['list_saved_searches'](config, {})


@pytest.mark.parametrize('bad', ['ftp://host', 'http://user' + ':pw@host', 'http://host/?a=b', 'not a url'])
def test_malformed_override_rejected(conn, bad):
    from connectors.core.connector import ConnectorError
    with pytest.raises(ConnectorError):
        conn.AzureClient({**CONFIG, 'management_host': bad})
