"""The base-URL override fields: empty keeps the real Azure hosts, a URL sends every call to a stub server."""

import pytest

DEFAULT_CONFIG = {'tenant_id': 'tenant-1', 'client_id': 'app', 'client_secret': 'secret-1',
                  'subscription_id': '11111111-2222-3333-4444-555555555555', 'vault_name': 'kv-example'}


@pytest.fixture
def conn(package):
    import importlib
    return importlib.import_module(package.__name__ + '.connections')


def _client(conn, **config):
    return conn.KeyVaultClient(**{**{k: DEFAULT_CONFIG[k] for k in ('tenant_id', 'client_id', 'client_secret')}, **config})


def test_defaults_unchanged_without_override_fields(conn):
    client = _client(conn, vault_name='kv-example')
    assert client.authority == 'https://login.microsoftonline.com'
    assert client._base('management') == ('https://management.azure.com', conn.ARM_SCOPE, conn.ARM_API_VERSION)
    assert client._base('vault')[0] == 'https://kv-example.vault.azure.net'
    # empty strings (a saved configuration with the new fields blank) behave the same
    blank = _client(conn, vault_name='kv-example', auth_base_url='', api_base_url='  ', vault_base_url=None)
    assert blank.authority == client.authority and blank._base('management') == client._base('management')
    assert blank._base('vault') == client._base('vault')


def test_operation_reaches_stub_server(package, stub):
    import importlib
    ops = importlib.import_module(package.__name__ + '.operations')
    stub.route('GET', r'/arm/subscriptions/[^/]+/providers/Microsoft\.KeyVault/vaults', {'value': [{'name': 'kv-example'}]})
    stub.route('GET', r'/vault/secrets/db-password', {'value': 's3cret', 'id': 'https://stub/secrets/db-password/1'})
    config = {**DEFAULT_CONFIG, 'verify_ssl': True, 'auth_base_url': stub.url + '/login', 'api_base_url': stub.url + '/arm/',
              'vault_base_url': stub.url + '/vault'}
    result = ops.operations['list_key_vault'](config, {})
    assert 'kv-example' in str(result)
    ops.operations['get_secret'](config, {'secret_name': 'db-password'})
    paths = stub.paths()
    assert ('POST', '/login/tenant-1/oauth2/v2.0/token') in paths
    assert any(p.startswith('/arm/subscriptions/') for _, p in paths)
    assert ('GET', '/vault/secrets/db-password') in paths
    # the bearer token the stub issued is what the API calls carry
    assert all(r['headers'].get('Authorization') == 'Bearer stub-token' for r in stub.requests if r['method'] == 'GET')


def test_error_from_stub_surfaces(package, stub):
    import importlib
    ops = importlib.import_module(package.__name__ + '.operations')
    stub.route('GET', r'/vault/secrets/missing', {'error': {'code': 'SecretNotFound', 'message': 'nope'}}, status=404)
    config = {**DEFAULT_CONFIG, 'auth_base_url': stub.url + '/login', 'vault_base_url': stub.url + '/vault'}
    with pytest.raises(Exception, match='SecretNotFound'):
        ops.operations['get_secret'](config, {'secret_name': 'missing'})


@pytest.mark.parametrize('bad', ['ftp://host', 'http://user' + ':pw@host', 'http://host/?a=b', 'not a url', 'http://host/#x'])
def test_malformed_override_rejected(conn, package, bad):
    from connectors.core.connector import ConnectorError
    with pytest.raises(ConnectorError):
        _client(conn, api_base_url=bad)
