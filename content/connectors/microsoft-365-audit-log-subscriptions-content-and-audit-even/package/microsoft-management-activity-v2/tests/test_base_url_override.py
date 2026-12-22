"""The base-URL override fields: empty keeps the real Microsoft hosts, a URL sends every call to a stub server."""

import importlib

import pytest

BASE = {'tenant_id': 'tenant-1', 'client_id': 'app', 'client_secret': 'secret-1'}


def _mod(package, name):
    return importlib.import_module(package.__name__ + '.' + name)


def test_defaults_unchanged_without_override_fields(package):
    auth, api = _mod(package, 'auth'), _mod(package, 'api')
    for config in (None, {}, dict(BASE), {**BASE, 'auth_base_url': '', 'api_base_url': '  '}):
        assert auth.login_base(config) == 'https://login.microsoftonline.com'
        assert auth.manage_api_root(config) == 'https://manage.office.com/api/v1.0'
    client = api.ActivityClient(dict(BASE))
    assert client.feed_root == 'https://manage.office.com/api/v1.0/tenant-1/activity/feed'
    api.assert_manage_host('https://manage.office.com/x')
    with pytest.raises(Exception, match='Refusing'):
        api.assert_manage_host('http://127.0.0.1:1/x')


def test_operation_reaches_stub_server(package, stub):
    ops = _mod(package, 'operations')
    stub.route('GET', r'/manage/api/v1\.0/tenant-1/activity/feed/subscriptions/list',
               [{'contentType': 'Audit.General', 'status': 'enabled', 'webhook': None}])
    config = {**BASE, 'auth_base_url': stub.url + '/login', 'api_base_url': stub.url + '/manage/'}
    result = ops.health_check(config, {})
    assert result['enabled_content_types'] == ['Audit.General']
    assert ('POST', '/login/tenant-1/oauth2/v2.0/token') in stub.paths()
    assert ('GET', '/manage/api/v1.0/tenant-1/activity/feed/subscriptions/list') in stub.paths()


def test_blob_uri_on_override_host_allowed_foreign_refused(package, stub):
    ops = _mod(package, 'operations')
    stub.route('GET', r'/blob/1', [{'Id': 'r1'}])
    config = {**BASE, 'auth_base_url': stub.url + '/login', 'api_base_url': stub.url}
    assert ops.get_content(config, {'content_uri': stub.url + '/blob/1'}) == [{'Id': 'r1'}]
    with pytest.raises(Exception, match='Refusing'):
        ops.get_content(config, {'content_uri': 'https://evil.example/blob/1'})


def test_error_from_stub_surfaces(package, stub):
    ops = _mod(package, 'operations')
    stub.route('GET', r'/manage/api/v1\.0/tenant-1/activity/feed/subscriptions/list',
               {'error': {'code': 'AF20024', 'message': 'not enabled'}}, status=400)
    config = {**BASE, 'auth_base_url': stub.url + '/login', 'api_base_url': stub.url + '/manage'}
    with pytest.raises(Exception, match='AF20024'):
        ops.health_check(config, {})


@pytest.mark.parametrize('bad', ['ftp://host', 'http://user' + ':pw@host', 'http://host/?a=b', 'not a url', 'http://host/#x'])
def test_malformed_override_rejected(package, bad):
    auth = _mod(package, 'auth')
    with pytest.raises(Exception):
        auth.manage_api_root({'api_base_url': bad})
