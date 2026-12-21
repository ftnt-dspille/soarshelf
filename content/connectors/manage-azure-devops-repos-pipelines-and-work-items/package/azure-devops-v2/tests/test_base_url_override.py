"""The base-URL override fields: empty keeps the real Azure DevOps hosts, URLs send calls to a stub server."""

import importlib

import pytest

GUID = '11111111-2222-3333-4444-555555555555'
CONFIG = {'organization': 'org-example', 'tenant_id': GUID, 'client_id': GUID, 'client_secret': 'secret-1'}


@pytest.fixture
def conn(package):
    return importlib.import_module(package.__name__ + '.connections')


def test_defaults_unchanged_without_override_fields(conn):
    client = conn.AzureDevOpsClient(dict(CONFIG))
    assert client.org_base == 'https://dev.azure.com/org-example'
    assert client.vssps_base == 'https://vssps.dev.azure.com/org-example'
    assert client.vsaex_base == 'https://vsaex.dev.azure.com/org-example'
    assert client.audit_base == 'https://auditservice.dev.azure.com/org-example'
    assert client._token.authority == 'https://login.microsoftonline.com'
    blank = conn.AzureDevOpsClient({**CONFIG, 'auth_base_url': '', 'vssps_base_url': ' ', 'vsaex_base_url': None,
                                    'audit_base_url': ''})
    assert (blank.vssps_base, blank.vsaex_base, blank.audit_base) == (client.vssps_base, client.vsaex_base,
                                                                      client.audit_base)
    assert not blank._extra_hosts


def test_real_host_allow_list_still_refuses_other_hosts(conn):
    from connectors.core.connector import ConnectorError
    client = conn.AzureDevOpsClient(dict(CONFIG))
    with pytest.raises(ConnectorError, match='outside Azure DevOps'):
        client.request('GET', '/_apis/projects', base='https://example.com/org')


def test_operation_reaches_stub_server(package, stub):
    ops = importlib.import_module(package.__name__ + '.operations')
    stub.route('GET', r'/ado/org-example/_apis/projects', {'count': 1, 'value': [{'name': 'proj'}]})
    stub.route('GET', r'/vssps/org-example/_apis/graph/users', {'count': 0, 'value': []})
    config = {**CONFIG, 'server_url': stub.url + '/ado', 'auth_base_url': stub.url + '/login',
              'vssps_base_url': stub.url + '/vssps/'}
    assert ops.list_projects(config, {})['count'] == 1
    ops.list_users(config, {})
    paths = stub.paths()
    assert ('POST', '/login/%s/oauth2/v2.0/token' % GUID) in paths
    assert ('GET', '/ado/org-example/_apis/projects') in paths
    assert ('GET', '/vssps/org-example/_apis/graph/users') in paths


def test_error_from_stub_surfaces(package, stub):
    ops = importlib.import_module(package.__name__ + '.operations')
    stub.route('GET', r'/ado/org-example/_apis/projects', {'message': 'denied'}, status=403)
    config = {**CONFIG, 'server_url': stub.url + '/ado', 'auth_base_url': stub.url}
    with pytest.raises(Exception, match='403'):
        ops.list_projects(config, {})


@pytest.mark.parametrize('bad', ['ftp://host', 'http://user' + ':pw@host', 'http://host/?a=b', 'not a url'])
def test_malformed_override_rejected(conn, bad):
    from connectors.core.connector import ConnectorError
    with pytest.raises(ConnectorError):
        conn.AzureDevOpsClient({**CONFIG, 'vssps_base_url': bad})
