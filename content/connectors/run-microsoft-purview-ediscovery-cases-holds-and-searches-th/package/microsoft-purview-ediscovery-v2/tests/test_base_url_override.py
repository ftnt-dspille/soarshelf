"""Authority Host and Graph Host accept a mock server URL; empty or a bare host keeps today's behavior."""

import importlib

import pytest

BASE = {'tenant_id': 'tenant-1', 'client_id': 'app', 'client_secret': 'secret-1', 'verify_ssl': False, 'timeout': 20}
CASES = r'/graph/v1\.0/security/cases/ediscoveryCases'


@pytest.fixture
def mods(package):
    return (importlib.import_module(package.__name__ + '.auth'),
            importlib.import_module(package.__name__ + '.connections'))


def test_defaults_unchanged(mods):
    auth_mod, conn = mods
    for extra in ({}, {'authority_host': '', 'graph_host': ''},
                  {'authority_host': 'https://login.microsoftonline.com', 'graph_host': 'https://graph.microsoft.com'}):
        auth = auth_mod.GraphAuth({**BASE, **extra})
        assert auth.authority == 'https://login.microsoftonline.com/tenant-1'
        assert auth.graph_base == 'https://graph.microsoft.com'
        assert auth.scope == 'https://graph.microsoft.com/.default'
        assert conn.EdiscoveryClient({**BASE, **extra}).absolute('/v1.0/x') == 'https://graph.microsoft.com/v1.0/x'
    us = auth_mod.GraphAuth({**BASE, 'graph_host': 'graph.microsoft.us'})
    assert us.graph_base == 'https://graph.microsoft.us' and us.scope == 'https://graph.microsoft.us/.default'
    assert us.authority == 'https://login.microsoftonline.us/tenant-1'


def test_operation_reaches_stub_server(package, stub):
    ops = importlib.import_module(package.__name__ + '.operations')
    stub.route('GET', CASES, {'value': [{'id': 'case-1', 'displayName': 'Example case'}]})
    config = {**BASE, 'authority_host': stub.url + '/login', 'graph_host': stub.url + '/graph/'}
    result = ops.list_cases(config, {})
    assert 'Example case' in str(result)
    assert ('POST', '/login/tenant-1/oauth2/v2.0/token') in stub.paths()
    assert ('GET', '/graph/v1.0/security/cases/ediscoveryCases') in stub.paths()
    assert stub.requests[-1]['headers']['Authorization'] == 'Bearer stub-token'


def test_error_from_stub_surfaces(package, stub):
    ops = importlib.import_module(package.__name__ + '.operations')
    stub.route('GET', CASES, {'error': {'code': 'Forbidden', 'message': 'missing permission'}}, status=403)
    config = {**BASE, 'authority_host': stub.url + '/login', 'graph_host': stub.url + '/graph'}
    with pytest.raises(Exception, match='403'):
        ops.list_cases(config, {})


@pytest.mark.parametrize('field', ['authority_host', 'graph_host'])
@pytest.mark.parametrize('bad', ['ftp://host/x', 'http://user' + ':pw@host/x', 'https://host/x?a=b', 'https://host/x#f'])
def test_malformed_override_rejected(mods, field, bad):
    from connectors.core.connector import ConnectorError
    with pytest.raises(ConnectorError):
        mods[0].GraphAuth({**BASE, field: bad})
