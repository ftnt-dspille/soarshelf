"""Authority Host and Graph Host accept a mock server URL; empty or a bare host keeps today's behavior."""

import importlib

import pytest

BASE = {'auth_method': 'Client Secret', 'tenant_id': 'tenant-1', 'client_id': 'app', 'client_secret': 'secret-1',
        'verify_ssl': False, 'timeout': 20}


@pytest.fixture
def mods(package):
    return (importlib.import_module(package.__name__ + '.auth'),
            importlib.import_module(package.__name__ + '.connections'))


def test_defaults_unchanged(mods):
    auth_mod, _ = mods
    for extra in ({}, {'authority_host': '', 'graph_host': ''},
                  {'authority_host': 'https://login.microsoftonline.com', 'graph_host': 'graph.microsoft.com'}):
        auth = auth_mod.GraphAuth({**BASE, **extra})
        assert auth.authority == 'https://login.microsoftonline.com/tenant-1'
        assert auth.graph_base == 'https://graph.microsoft.com'
        assert auth.scopes == ['https://graph.microsoft.com/.default']
    sovereign = auth_mod.GraphAuth({**BASE, 'graph_host': 'graph.microsoft.us', 'authority_host': 'login.microsoftonline.us'})
    assert sovereign.graph_base == 'https://graph.microsoft.us'
    assert sovereign.authority == 'https://login.microsoftonline.us/tenant-1'
    assert sovereign.scopes == ['https://graph.microsoft.us/.default']


def test_operation_reaches_stub_server(package, stub):
    ops = importlib.import_module(package.__name__ + '.operations')
    stub.route('GET', r'/graph/v1\.0/users', {'value': [{'id': 'u1', 'displayName': 'Example User'}]})
    config = {**BASE, 'authority_host': stub.url + '/login', 'graph_host': stub.url + '/graph/'}
    result = ops.execute_graph_request(config, {'method': 'GET', 'url': '/users'})
    assert 'Example User' in str(result)
    paths = stub.paths()
    assert ('POST', '/login/tenant-1/oauth2/v2.0/token') in paths
    assert ('GET', '/graph/v1.0/users') in paths
    assert stub.requests[-1]['headers']['Authorization'] == 'Bearer stub-token'


def test_error_from_stub_surfaces(package, stub):
    ops = importlib.import_module(package.__name__ + '.operations')
    stub.route('GET', r'/graph/v1\.0/users/missing', {'error': {'code': 'Request_ResourceNotFound', 'message': 'nope'}}, status=404)
    config = {**BASE, 'authority_host': stub.url + '/login', 'graph_host': stub.url + '/graph'}
    with pytest.raises(Exception, match='Request_ResourceNotFound'):
        ops.execute_graph_request(config, {'method': 'GET', 'url': '/users/missing'})


@pytest.mark.parametrize('field', ['authority_host', 'graph_host'])
@pytest.mark.parametrize('bad', ['ftp://host/x', 'http://user' + ':pw@host/x', 'https://host/x?a=b', 'https://host/x#f'])
def test_malformed_override_rejected(mods, field, bad):
    from connectors.core.connector import ConnectorError
    with pytest.raises(ConnectorError):
        mods[0].GraphAuth({**BASE, field: bad})
