"""The base-URL override fields: empty keeps the real Azure hosts, a URL sends every call to a stub server."""

import importlib

import pytest

CONFIG = {'tenant_id': 'tenant-1', 'client_id': 'app', 'client_secret': 'secret-1',
          'subscription_id': '11111111-2222-3333-4444-555555555555', 'resource_group_name': 'rg-example'}


@pytest.fixture
def conn(package):
    return importlib.import_module(package.__name__ + '.connections')


def test_defaults_unchanged_without_override_fields(conn):
    client = conn.FirewallClient(dict(CONFIG))
    assert (client.resource, client.authority) == ('https://management.azure.com', 'https://login.microsoftonline.com')
    blank = conn.FirewallClient({**CONFIG, 'api_base_url': '', 'auth_base_url': '  '})
    assert (blank.resource, blank.authority) == (client.resource, client.authority)
    assert blank.scope_resource == 'https://management.azure.com'


def test_operation_reaches_stub_server(package, stub):
    ops = importlib.import_module(package.__name__ + '.operations')
    stub.route('GET', r'/arm/subscriptions/[^/]+/resourceGroups/rg-example/providers/Microsoft\.Network/azureFirewalls',
               {'value': [{'name': 'fw-example'}]})
    config = {**CONFIG, 'auth_base_url': stub.url + '/login', 'api_base_url': stub.url + '/arm/'}
    assert ops.check_health(config)['firewall_count'] == 1
    assert ('POST', '/login/tenant-1/oauth2/v2.0/token') in stub.paths()
    token_request = [r for r in stub.requests if r['method'] == 'POST'][0]
    assert 'scope=https%3A%2F%2Fmanagement.azure.com%2F.default' in token_request['body']  # scope stays real
    assert all(r['headers'].get('Authorization') == 'Bearer stub-token' for r in stub.requests if r['method'] == 'GET')


def test_error_from_stub_surfaces(package, stub):
    ops = importlib.import_module(package.__name__ + '.operations')
    stub.route('GET', r'/arm/.*', {'error': {'code': 'AuthorizationFailed', 'message': 'nope'}}, status=403)
    config = {**CONFIG, 'auth_base_url': stub.url, 'api_base_url': stub.url + '/arm'}
    with pytest.raises(Exception, match='AuthorizationFailed'):
        ops.check_health(config)


@pytest.mark.parametrize('bad', ['ftp://host', 'http://user' + ':pw@host', 'http://host/?a=b', 'not a url'])
def test_malformed_override_rejected(conn, bad):
    from connectors.core.connector import ConnectorError
    with pytest.raises(ConnectorError):
        conn.FirewallClient({**CONFIG, 'api_base_url': bad})
