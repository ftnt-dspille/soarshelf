"""The base-URL override fields: empty keeps the real Azure hosts, a URL sends every call to a stub server."""

import importlib

import pytest

CONFIG = {'tenant_id': 'tenant-1', 'client_id': 'app', 'client_secret': 'secret-1'}


@pytest.fixture
def conn(package):
    return importlib.import_module(package.__name__ + '.connections')


def test_defaults_unchanged_without_override_fields(conn):
    client = conn.AzureNetworkSecurityGroupClient(dict(CONFIG))
    assert (client.resource, client.authority) == ('https://management.azure.com', 'https://login.microsoftonline.com')
    blank = conn.AzureNetworkSecurityGroupClient({**CONFIG, 'api_base_url': '', 'auth_base_url': '  '})
    assert (blank.resource, blank.authority) == (client.resource, client.authority)
    assert conn.ARM_SCOPE == 'https://management.azure.com/.default'


def test_operation_reaches_stub_server(package, stub):
    ops = importlib.import_module(package.__name__ + '.operations')
    stub.route('GET', r'/arm/subscriptions', {'value': [{'subscriptionId': 'sub-1', 'displayName': 'Example'}]})
    config = {**CONFIG, 'auth_base_url': stub.url + '/login', 'api_base_url': stub.url + '/arm/'}
    assert ops.operations['health_check'](config, {})['connected'] is True
    assert ('POST', '/login/tenant-1/oauth2/v2.0/token') in stub.paths()
    assert ('GET', '/arm/subscriptions') in stub.paths()


def test_error_from_stub_surfaces(package, stub):
    ops = importlib.import_module(package.__name__ + '.operations')
    stub.route('GET', r'/arm/subscriptions', {'error': {'code': 'AuthorizationFailed', 'message': 'nope'}}, status=403)
    config = {**CONFIG, 'auth_base_url': stub.url, 'api_base_url': stub.url + '/arm'}
    with pytest.raises(Exception, match='403'):
        ops.operations['health_check'](config, {})


@pytest.mark.parametrize('bad', ['ftp://host', 'http://user' + ':pw@host', 'http://host/?a=b', 'not a url'])
def test_malformed_override_rejected(conn, bad):
    from connectors.core.connector import ConnectorError
    with pytest.raises(ConnectorError):
        conn.AzureNetworkSecurityGroupClient({**CONFIG, 'api_base_url': bad})
