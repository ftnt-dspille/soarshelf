"""The API base URL override: empty keeps the real feed host, a URL sends every call to a stub server."""

import importlib

import pytest


def _ops(package):
    return importlib.import_module(package.__name__ + '.operations')


def test_defaults_unchanged_without_override_field(package):
    ops = _ops(package)
    for config in (None, {}, {'regions': 'Worldwide'}, {'api_base_url': ''}, {'api_base_url': '  '}):
        assert ops.feed_base(config) == 'https://endpoints.office.com'
    url = ops.build_feed_url('endpoints', 'Worldwide', ['All'], 'rid', 'endpoints')
    assert url == 'https://endpoints.office.com/endpoints/Worldwide?ClientRequestId=rid'


def test_operation_reaches_stub_server(package, stub):
    ops = _ops(package)
    stub.route('GET', r'/o365/version/Worldwide', {'instance': 'Worldwide', 'latest': '2026010100'})
    stub.route('GET', r'/o365/endpoints/Worldwide',
               [{'id': 1, 'serviceArea': 'Exchange', 'ips': ['203.0.113.0/24'], 'urls': ['mail.example.com']}])
    config = {'regions': 'Worldwide', 'services': 'All', 'api_base_url': stub.url + '/o365/'}
    result = ops.fetch_indicator(config, {'indicator_type': 'both'})
    assert result['count'] == 2
    assert result['feedURL'].startswith(stub.url + '/o365/endpoints/Worldwide')
    assert ('GET', '/o365/version/Worldwide') in stub.paths()
    assert ops.check_health_ex(config) is True


def test_error_from_stub_surfaces(package, stub):
    ops = _ops(package)
    stub.route('GET', r'/o365/version/Worldwide', {'error': 'down'}, status=503)
    with pytest.raises(Exception, match='HTTP 503'):
        ops.fetch_indicator({'api_base_url': stub.url + '/o365'}, {})


def test_execute_api_request_uses_override(package, stub):
    ops = _ops(package)
    stub.route('GET', r'/o365/version/Worldwide', {'instance': 'Worldwide', 'latest': '1'})
    result = ops.execute_api_request({'api_base_url': stub.url + '/o365'}, {'endpoint': '/version/Worldwide'})
    assert result['status_code'] == 200 and result['body']['latest'] == '1'


@pytest.mark.parametrize('bad', ['ftp://host', 'http://user' + ':pw@host', 'http://host/?a=b', 'not a url', 'http://host/#x'])
def test_malformed_override_rejected(package, bad):
    with pytest.raises(Exception):
        _ops(package).feed_base({'api_base_url': bad})
