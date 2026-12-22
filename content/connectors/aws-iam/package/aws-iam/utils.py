""" Copyright start
  Copyright (C) 2008 - 2026 Fortinet Inc.
  All rights reserved.
  FORTINET CONFIDENTIAL & FORTINET PROPRIETARY SOURCE CODE
  Copyright end """

import datetime
import json
import boto3
import requests
from connectors.core.connector import get_logger, ConnectorError

logger = get_logger('aws-iam')
TEMP_CRED_ENDPOINT = 'http://169.254.169.254/latest/meta-data/iam/security-credentials/{}'
IMDSv2_TOKEN_ENDPOINT = 'http://169.254.169.254/latest/api/token'
# IAM is a global service; each AWS partition has one fixed signing region.
DEFAULT_REGION = 'us-east-1'
REGIONS = ('us-east-1', 'us-gov-west-1', 'cn-north-1')


def _get_region(config):
    region = (config.get('aws_region') or DEFAULT_REGION).strip()
    if region not in REGIONS:
        raise ConnectorError('Unsupported AWS Region [{}]. Supported: {}'.format(region, ', '.join(REGIONS)))
    return region


def _get_partition(config):
    region = _get_region(config)
    if region.startswith('cn-'):
        return 'aws-cn'
    if region.startswith('us-gov-'):
        return 'aws-us-gov'
    return 'aws'


def _change_date_format(obj):
    if isinstance(obj, datetime.datetime):
        return obj.isoformat()
    if isinstance(obj, (bytes, bytearray)):
        return obj.decode('utf-8', errors='replace')
    return str(obj)


def _jsonable(obj):
    """Convert boto3 response (datetime etc.) into plain JSON types and drop ResponseMetadata."""
    obj = json.loads(json.dumps(obj, default=_change_date_format))
    if isinstance(obj, dict):
        obj.pop('ResponseMetadata', None)
    return obj


def _to_list(value):
    """Accept a comma separated string or a list and return a clean list of strings."""
    if not value:
        return []
    if isinstance(value, str):
        value = value.replace('\n', ',').split(',')
    return [str(v).strip() for v in value if str(v).strip()]


def _endpoint_url(config):
    """API endpoint override for mocks and proxies (the API Base URL (override) config
    field). Empty or missing - the normal case - means the vendor's own endpoints:
    boto3 then builds exactly the same client as before this field existed."""
    return (config.get('api_base_url') or '').strip() or None


def _get_temp_credentials(config):
    try:
        role = config.get('aws_iam_role')
        token_resp = requests.put(IMDSv2_TOKEN_ENDPOINT,
                                  headers={'X-aws-ec2-metadata-token-ttl-seconds': '21600'},
                                  timeout=10)
        if not token_resp.ok:
            raise ConnectorError('Failed to get IMDSv2 token: {}'.format(token_resp.text))
        resp = requests.get(TEMP_CRED_ENDPOINT.format(role),
                            headers={'X-aws-ec2-metadata-token': token_resp.text},
                            timeout=10)
        if resp.ok:
            return resp.json()
        logger.error(resp.text)
        raise ConnectorError('Unable to validate the credentials')
    except Exception as err:
        logger.exception(err)
        raise ConnectorError(err)


def _assume_a_role(data, params, region, endpoint_url=None):
    try:
        sts = boto3.client('sts', region_name=region,
                           aws_access_key_id=data.get('AccessKeyId'),
                           aws_secret_access_key=data.get('SecretAccessKey'),
                           aws_session_token=data.get('Token'), endpoint_url=endpoint_url)
        resp = sts.assume_role(RoleArn=params.get('role_arn'), RoleSessionName=params.get('session_name'))
        cred = resp['Credentials']
        return boto3.session.Session(region_name=region,
                                     aws_access_key_id=cred['AccessKeyId'],
                                     aws_secret_access_key=cred['SecretAccessKey'],
                                     aws_session_token=cred['SessionToken'])
    except Exception as err:
        logger.exception(err)
        raise ConnectorError(err)


def _get_session(config, params):
    config_type = config.get('config_type')
    region = _get_region(config)
    assume_role = params.get('assume_role', False)
    if config_type == 'IAM Role':
        if not assume_role:
            raise ConnectorError('Please Assume a Role to execute actions')
        data = _get_temp_credentials(config)
        return _assume_a_role(data, params, region, _endpoint_url(config))
    key_id = config.get('aws_access_key')
    key_secret = config.get('aws_secret_access_key')
    if assume_role:
        data = {'AccessKeyId': key_id, 'SecretAccessKey': key_secret, 'Token': None}
        return _assume_a_role(data, params, region, _endpoint_url(config))
    return boto3.session.Session(region_name=region, aws_access_key_id=key_id,
                                 aws_secret_access_key=key_secret)


def _get_iam_client(config, params):
    try:
        return _get_session(config, params).client('iam', endpoint_url=_endpoint_url(config))
    except Exception as err:
        logger.exception(err)
        raise ConnectorError(err)
