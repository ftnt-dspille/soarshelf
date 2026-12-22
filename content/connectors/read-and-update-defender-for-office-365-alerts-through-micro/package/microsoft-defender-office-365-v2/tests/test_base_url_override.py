"""The base-URL override fields: empty keeps the real Microsoft hosts, a URL sends every call to a stub server."""

import importlib

import pytest

BASE = {'tenant_id': 'tenant-1', 'client_id': 'app', 'client_secret': 'secret-1'}


def _mod(package, name):
    return importlib.import_module(package.__name__ + '.' + name)


def test_defaults_unchanged_without_override_fields(package):
    auth, client = _mod(package, 'auth'), _mod(package, 'client')
    for config in (None, {}, dict(BASE), {**BASE, 'auth_base_url': '', 'api_base_url': '  '}):
        assert auth.login_base(config) == 'https://login.microsoftonline.com'
        assert auth.graph_base_for(config) == 'https://graph.microsoft.com/v1.0'
        assert client.resolve_url('/security/alerts_v2', config) == 'https://graph.microsoft.com/v1.0/security/alerts_v2'
    assert client.resolve_url('/security/alerts_v2') == 'https://graph.microsoft.com/v1.0/security/alerts_v2'


def test_operation_reaches_stub_server(package, stub):
    ops = _mod(package, 'operations')
    stub.route('GET', r'/graph/v1\.0/security/alerts_v2', {'value': [{'id': 'a1'}]})
    config = {**BASE, 'auth_base_url': stub.url + '/login', 'api_base_url': stub.url + '/graph/'}
    assert ops.health_check(config) == {'status': 'ok', 'count': 1}
    assert ('POST', '/login/tenant-1/oauth2/v2.0/token') in stub.paths()
    assert ('GET', '/graph/v1.0/security/alerts_v2') in stub.paths()


def test_error_from_stub_surfaces(package, stub):
    ops = _mod(package, 'operations')
    stub.route('GET', r'/graph/v1\.0/security/alerts_v2', {'error': {'code': 'ResourceNotFound', 'message': 'no'}}, status=404)
    config = {**BASE, 'auth_base_url': stub.url + '/login', 'api_base_url': stub.url + '/graph'}
    with pytest.raises(Exception, match='ResourceNotFound'):
        ops.health_check(config)


def test_foreign_host_still_refused_with_override(package, stub):
    client = _mod(package, 'client')
    config = {**BASE, 'api_base_url': stub.url + '/graph'}
    with pytest.raises(Exception, match='Refusing'):
        client.resolve_url('https://evil.example/x', config)


@pytest.mark.parametrize('bad', ['ftp://host', 'http://user' + ':pw@host', 'http://host/?a=b', 'not a url', 'http://host/#x'])
def test_malformed_override_rejected(package, bad):
    auth = _mod(package, 'auth')
    with pytest.raises(Exception):
        auth.graph_base_for({'api_base_url': bad})
