"""The base-URL override fields: empty keeps the real hosts, a URL sends every call to a stub server."""

import importlib

import pytest

CLUSTER = 'https://adx-example.eastus.kusto.windows.net'
CONFIG = {'cluster_url': CLUSTER, 'tenant_id': 'tenant-1', 'client_id': 'app', 'client_secret': 'secret-1'}


@pytest.fixture
def conn(package):
    return importlib.import_module(package.__name__ + '.connections')


def _client(conn, **extra):
    config = {**CONFIG, **extra}
    return conn.ADXClient(config['cluster_url'], config['tenant_id'], config['client_id'], config['client_secret'],
                          auth_base_url=config.get('auth_base_url'), api_base_url=config.get('api_base_url'))


def test_defaults_unchanged_without_override_fields(conn):
    client = _client(conn)
    assert client.base_url == CLUSTER and client.cluster == CLUSTER
    assert client.authority_host == 'https://login.microsoftonline.com'
    assert client._authority('/oauth2/v2.0/token') == 'https://login.microsoftonline.com/tenant-1//oauth2/v2.0/token'
    blank = _client(conn, auth_base_url='', api_base_url='  ')
    assert (blank.base_url, blank.authority_host) == (client.base_url, client.authority_host)


def test_operation_reaches_stub_server(package, stub):
    ops = importlib.import_module(package.__name__ + '.operations')
    stub.route('POST', r'/cluster/v1/rest/mgmt', {'Tables': [{'TableName': 'Table_0', 'Columns': [
        {'ColumnName': 'DatabaseName', 'ColumnType': 'string'}], 'Rows': [['db1']]}]})
    config = {**CONFIG, 'auth_base_url': stub.url + '/login', 'api_base_url': stub.url + '/cluster/'}
    assert ops.list_databases(config)['databases'] == ['db1']
    assert ('POST', '/login/tenant-1/oauth2/v2.0/token') in stub.paths()
    assert ('POST', '/cluster/v1/rest/mgmt') in stub.paths()
    assert 'scope=' + 'https%3A%2F%2Fadx-example.eastus.kusto.windows.net%2F.default' in stub.requests[0]['body']


def test_error_from_stub_surfaces(package, stub):
    ops = importlib.import_module(package.__name__ + '.operations')
    stub.route('POST', r'/cluster/v1/rest/mgmt', {'error': {'code': 'Forbidden', 'message': 'nope'}}, status=403)
    config = {**CONFIG, 'auth_base_url': stub.url, 'api_base_url': stub.url + '/cluster'}
    with pytest.raises(Exception, match='403'):
        ops.list_databases(config)


@pytest.mark.parametrize('bad', ['ftp://host', 'http://user' + ':pw@host', 'http://host/?a=b', 'not a url'])
def test_malformed_override_rejected(conn, bad):
    from connectors.core.connector import ConnectorError
    with pytest.raises(ConnectorError):
        _client(conn, api_base_url=bad)
