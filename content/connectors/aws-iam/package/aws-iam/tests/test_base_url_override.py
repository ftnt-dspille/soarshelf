"""The API Base URL (override) config field must leave the default behavior unchanged.

With the field missing (old saved configurations) or empty, the IAM and STS clients
resolve to exactly the endpoint a client built without the field resolves to - the
same URLs the connector built before the field existed. With a value, both clients
point at the override (a mock or proxy URL).
"""
import boto3
import pytest


def _iam_endpoint(config, package):
    client = package.utils._get_session(config, {}).client('iam', endpoint_url=package.utils._endpoint_url(config))
    return client.meta.endpoint_url


def _iam_endpoint_baseline(config, package):
    """A client built the way the connector built it before the field existed."""
    return package.utils._get_session(config, {}).client('iam').meta.endpoint_url


def _sts_endpoint(config, package, override=True):
    kwargs = {'endpoint_url': package.utils._endpoint_url(config)} if override else {}
    client = boto3.client('sts', region_name=package.utils._get_region(config),
                          aws_access_key_id=config.get('aws_access_key'),
                          aws_secret_access_key=config.get('aws_secret_access_key'), **kwargs)
    return client.meta.endpoint_url


@pytest.mark.parametrize('cfg', [{}, {'api_base_url': ''}, {'api_base_url': '   '}],
                         ids=['field missing', 'empty', 'whitespace'])
def test_default_unchanged_without_the_field(cfg, package):
    config = {'config_type': 'Access Credentials', 'aws_region': 'us-east-1',
              'aws_access_key': 'k', 'aws_secret_access_key': 's', **cfg}
    assert _iam_endpoint(config, package) == _iam_endpoint_baseline(config, package)
    assert _sts_endpoint(config, package) == _sts_endpoint(config, package, override=False)


def test_override_points_both_clients_at_the_mock(package):
    config = {'config_type': 'Access Credentials', 'aws_region': 'us-east-1',
              'aws_access_key': 'k', 'aws_secret_access_key': 's',
              'api_base_url': 'http://mock.example.com:8765/aws-iam'}
    assert _iam_endpoint(config, package) == 'http://mock.example.com:8765/aws-iam'
    assert _sts_endpoint(config, package) == 'http://mock.example.com:8765/aws-iam'
