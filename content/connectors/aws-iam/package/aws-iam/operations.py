""" Copyright start
  Copyright (C) 2008 - 2026 Fortinet Inc.
  All rights reserved.
  FORTINET CONFIDENTIAL & FORTINET PROPRIETARY SOURCE CODE
  Copyright end """

import csv
import io
import json
import time
import boto3
from botocore.exceptions import ClientError
from connectors.core.connector import get_logger, ConnectorError
from .utils import _get_partition, _get_region, _get_iam_client, _get_session, _get_temp_credentials, _endpoint_url, _jsonable, _to_list

logger = get_logger('aws-iam')

ENTITY_TYPES = ('User', 'Role', 'Group')


# --------------------------------------------------------------------------- helpers
def _deny_all_arn(config, params):
    custom = (params.get('policy_arn') or '').strip()
    return custom or 'arn:{}:iam::aws:policy/AWSDenyAll'.format(_get_partition(config))


def _ok(message, **extra):
    result = {'status': 'Success', 'message': message}
    result.update(extra)
    return result


def _error_code(err):
    return err.response.get('Error', {}).get('Code', '') if isinstance(err, ClientError) else ''


def _call(fn, **kwargs):
    """Call a boto3 method, return None when the entity does not exist."""
    try:
        return fn(**kwargs)
    except ClientError as err:
        if _error_code(err) == 'NoSuchEntity':
            return None
        raise


def _paginate(client, method, key, **kwargs):
    items = []
    for page in client.get_paginator(method).paginate(**kwargs):
        items.extend(page.get(key, []))
    return items


def _require(params, name, title=None):
    value = params.get(name)
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ConnectorError('Parameter [{}] is required'.format(title or name))
    return value.strip() if isinstance(value, str) else value


def _entity(params):
    etype = _require(params, 'entity_type', 'Entity Type')
    if etype not in ENTITY_TYPES:
        raise ConnectorError('Entity Type must be one of: {}'.format(', '.join(ENTITY_TYPES)))
    return etype, _require(params, 'entity_name', 'Entity Name')


def _limit(items, params):
    max_items = params.get('max_items')
    if max_items:
        items = items[:int(max_items)]
    return items


# --------------------------------------------------------------------------- user
def list_users(config, params):
    client = _get_iam_client(config, params)
    names = _to_list(params.get('user_names'))
    if names:
        users, not_found = [], []
        for name in names:
            resp = _call(client.get_user, UserName=name)
            if resp:
                users.append(resp['User'])
            else:
                not_found.append(name)
        return _jsonable({'Users': users, 'NotFound': not_found})
    kwargs = {'PathPrefix': params['path_prefix']} if params.get('path_prefix') else {}
    users = _limit(_paginate(client, 'list_users', 'Users', **kwargs), params)
    return _jsonable({'Users': users, 'NotFound': []})


def get_user(config, params):
    client = _get_iam_client(config, params)
    name = _require(params, 'user_name', 'User Name')
    user = client.get_user(UserName=name)['User']
    login = _call(client.get_login_profile, UserName=name)
    result = {
        'User': user,
        'ConsoleLoginEnabled': bool(login),
        'LoginProfile': login.get('LoginProfile') if login else None,
        'AccessKeys': _paginate(client, 'list_access_keys', 'AccessKeyMetadata', UserName=name),
        'MFADevices': _paginate(client, 'list_mfa_devices', 'MFADevices', UserName=name),
        'AttachedPolicies': _paginate(client, 'list_attached_user_policies', 'AttachedPolicies', UserName=name),
        'InlinePolicyNames': _paginate(client, 'list_user_policies', 'PolicyNames', UserName=name),
        'Groups': _paginate(client, 'list_groups_for_user', 'Groups', UserName=name),
    }
    return _jsonable(result)


def _cleanup_user(client, name):
    steps = []
    if _call(client.delete_login_profile, UserName=name):
        steps.append('Deleted login profile')
    for key in _paginate(client, 'list_access_keys', 'AccessKeyMetadata', UserName=name):
        client.delete_access_key(UserName=name, AccessKeyId=key['AccessKeyId'])
        steps.append('Deleted access key {}'.format(key['AccessKeyId']))
    for cert in _paginate(client, 'list_signing_certificates', 'Certificates', UserName=name):
        client.delete_signing_certificate(UserName=name, CertificateId=cert['CertificateId'])
        steps.append('Deleted signing certificate {}'.format(cert['CertificateId']))
    for mfa in _paginate(client, 'list_mfa_devices', 'MFADevices', UserName=name):
        client.deactivate_mfa_device(UserName=name, SerialNumber=mfa['SerialNumber'])
        steps.append('Deactivated MFA device {}'.format(mfa['SerialNumber']))
    for ssh in client.list_ssh_public_keys(UserName=name).get('SSHPublicKeys', []):
        client.delete_ssh_public_key(UserName=name, SSHPublicKeyId=ssh['SSHPublicKeyId'])
        steps.append('Deleted SSH public key {}'.format(ssh['SSHPublicKeyId']))
    for cred in client.list_service_specific_credentials(UserName=name).get('ServiceSpecificCredentials', []):
        client.delete_service_specific_credential(
            UserName=name, ServiceSpecificCredentialId=cred['ServiceSpecificCredentialId'])
        steps.append('Deleted service specific credential {}'.format(cred['ServiceSpecificCredentialId']))
    for policy in _paginate(client, 'list_user_policies', 'PolicyNames', UserName=name):
        client.delete_user_policy(UserName=name, PolicyName=policy)
        steps.append('Deleted inline policy {}'.format(policy))
    for policy in _paginate(client, 'list_attached_user_policies', 'AttachedPolicies', UserName=name):
        client.detach_user_policy(UserName=name, PolicyArn=policy['PolicyArn'])
        steps.append('Detached policy {}'.format(policy['PolicyArn']))
    for group in _paginate(client, 'list_groups_for_user', 'Groups', UserName=name):
        client.remove_user_from_group(UserName=name, GroupName=group['GroupName'])
        steps.append('Removed from group {}'.format(group['GroupName']))
    return steps


def delete_user(config, params):
    client = _get_iam_client(config, params)
    name = _require(params, 'user_name', 'User Name')
    steps = _cleanup_user(client, name) if params.get('force') else []
    client.delete_user(UserName=name)
    return _ok('User {} deleted'.format(name), UserName=name, CleanupSteps=steps)


def disable_console_login(config, params):
    client = _get_iam_client(config, params)
    name = _require(params, 'user_name', 'User Name')
    if _call(client.delete_login_profile, UserName=name) is None:
        return _ok('User {} has no console login (already disabled)'.format(name), UserName=name, Changed=False)
    return _ok('Console login disabled for user {}'.format(name), UserName=name, Changed=True)


def enable_console_login(config, params):
    client = _get_iam_client(config, params)
    name = _require(params, 'user_name', 'User Name')
    password = _require(params, 'password', 'Password')
    reset = bool(params.get('password_reset_required', True))
    if _call(client.get_login_profile, UserName=name):
        client.update_login_profile(UserName=name, Password=password, PasswordResetRequired=reset)
        action = 'Password reset'
    else:
        client.create_login_profile(UserName=name, Password=password, PasswordResetRequired=reset)
        action = 'Console login enabled'
    return _ok('{} for user {}'.format(action, name), UserName=name, PasswordResetRequired=reset)


def list_access_keys(config, params):
    client = _get_iam_client(config, params)
    name = _require(params, 'user_name', 'User Name')
    keys = _paginate(client, 'list_access_keys', 'AccessKeyMetadata', UserName=name)
    for key in keys:
        used = client.get_access_key_last_used(AccessKeyId=key['AccessKeyId']).get('AccessKeyLastUsed', {})
        key['LastUsed'] = used
    return _jsonable({'UserName': name, 'AccessKeys': keys})


def _set_key_status(config, params, status):
    client = _get_iam_client(config, params)
    name = _require(params, 'user_name', 'User Name')
    key_id = _require(params, 'access_key_id', 'Access Key ID')
    client.update_access_key(UserName=name, AccessKeyId=key_id, Status=status)
    return _ok('Access key {} of user {} set to {}'.format(key_id, name, status),
               UserName=name, AccessKeyId=key_id, Status=status)


def inactive_access_key(config, params):
    return _set_key_status(config, params, 'Inactive')


def activate_access_key(config, params):
    return _set_key_status(config, params, 'Active')


def delete_access_key(config, params):
    client = _get_iam_client(config, params)
    name = _require(params, 'user_name', 'User Name')
    key_id = _require(params, 'access_key_id', 'Access Key ID')
    client.delete_access_key(UserName=name, AccessKeyId=key_id)
    return _ok('Access key {} of user {} deleted'.format(key_id, name), UserName=name, AccessKeyId=key_id)


def create_access_key(config, params):
    client = _get_iam_client(config, params)
    name = _require(params, 'user_name', 'User Name')
    # NOTE: the secret is only returned once by AWS.
    return _jsonable(client.create_access_key(UserName=name))


def list_mfa_devices(config, params):
    client = _get_iam_client(config, params)
    name = _require(params, 'user_name', 'User Name')
    devices = _paginate(client, 'list_mfa_devices', 'MFADevices', UserName=name)
    return _jsonable({'UserName': name, 'MFAEnabled': bool(devices), 'MFADevices': devices})


def deactivate_mfa_device(config, params):
    client = _get_iam_client(config, params)
    name = _require(params, 'user_name', 'User Name')
    serial = (params.get('serial_number') or '').strip()
    if serial:
        serials = [serial]
    else:
        serials = [d['SerialNumber'] for d in _paginate(client, 'list_mfa_devices', 'MFADevices', UserName=name)]
    for item in serials:
        client.deactivate_mfa_device(UserName=name, SerialNumber=item)
    return _ok('Deactivated {} MFA device(s) for user {}'.format(len(serials), name),
               UserName=name, DeactivatedDevices=serials)


# --------------------------------------------------------------------------- role
def list_roles(config, params):
    client = _get_iam_client(config, params)
    names = _to_list(params.get('role_names'))
    if names:
        roles, not_found = [], []
        for name in names:
            resp = _call(client.get_role, RoleName=name)
            if resp:
                roles.append(resp['Role'])
            else:
                not_found.append(name)
        return _jsonable({'Roles': roles, 'NotFound': not_found})
    kwargs = {'PathPrefix': params['path_prefix']} if params.get('path_prefix') else {}
    roles = _limit(_paginate(client, 'list_roles', 'Roles', **kwargs), params)
    return _jsonable({'Roles': roles, 'NotFound': []})


def get_role(config, params):
    client = _get_iam_client(config, params)
    name = _require(params, 'role_name', 'Role Name')
    result = {
        'Role': client.get_role(RoleName=name)['Role'],
        'AttachedPolicies': _paginate(client, 'list_attached_role_policies', 'AttachedPolicies', RoleName=name),
        'InlinePolicyNames': _paginate(client, 'list_role_policies', 'PolicyNames', RoleName=name),
        'InstanceProfiles': _paginate(client, 'list_instance_profiles_for_role', 'InstanceProfiles', RoleName=name),
    }
    return _jsonable(result)


def delete_role(config, params):
    client = _get_iam_client(config, params)
    name = _require(params, 'role_name', 'Role Name')
    steps = []
    if params.get('force'):
        for policy in _paginate(client, 'list_attached_role_policies', 'AttachedPolicies', RoleName=name):
            client.detach_role_policy(RoleName=name, PolicyArn=policy['PolicyArn'])
            steps.append('Detached policy {}'.format(policy['PolicyArn']))
        for policy in _paginate(client, 'list_role_policies', 'PolicyNames', RoleName=name):
            client.delete_role_policy(RoleName=name, PolicyName=policy)
            steps.append('Deleted inline policy {}'.format(policy))
        for prof in _paginate(client, 'list_instance_profiles_for_role', 'InstanceProfiles', RoleName=name):
            client.remove_role_from_instance_profile(InstanceProfileName=prof['InstanceProfileName'], RoleName=name)
            steps.append('Removed from instance profile {}'.format(prof['InstanceProfileName']))
    client.delete_role(RoleName=name)
    return _ok('Role {} deleted'.format(name), RoleName=name, CleanupSteps=steps)


# --------------------------------------------------------------------------- group
def list_groups(config, params):
    client = _get_iam_client(config, params)
    kwargs = {'PathPrefix': params['path_prefix']} if params.get('path_prefix') else {}
    groups = _limit(_paginate(client, 'list_groups', 'Groups', **kwargs), params)
    return _jsonable({'Groups': groups})


def get_group(config, params):
    client = _get_iam_client(config, params)
    name = _require(params, 'group_name', 'Group Name')
    group, users = None, []
    for page in client.get_paginator('get_group').paginate(GroupName=name):
        group = page['Group']
        users.extend(page.get('Users', []))
    return _jsonable({
        'Group': group,
        'Users': users,
        'AttachedPolicies': _paginate(client, 'list_attached_group_policies', 'AttachedPolicies', GroupName=name),
        'InlinePolicyNames': _paginate(client, 'list_group_policies', 'PolicyNames', GroupName=name),
    })


def list_groups_for_user(config, params):
    client = _get_iam_client(config, params)
    name = _require(params, 'user_name', 'User Name')
    return _jsonable({'UserName': name,
                      'Groups': _paginate(client, 'list_groups_for_user', 'Groups', UserName=name)})


def add_user_to_group(config, params):
    client = _get_iam_client(config, params)
    user, group = _require(params, 'user_name', 'User Name'), _require(params, 'group_name', 'Group Name')
    client.add_user_to_group(UserName=user, GroupName=group)
    return _ok('User {} added to group {}'.format(user, group), UserName=user, GroupName=group)


def remove_user_from_group(config, params):
    client = _get_iam_client(config, params)
    user, group = _require(params, 'user_name', 'User Name'), _require(params, 'group_name', 'Group Name')
    client.remove_user_from_group(UserName=user, GroupName=group)
    return _ok('User {} removed from group {}'.format(user, group), UserName=user, GroupName=group)


# --------------------------------------------------------------------------- policy
def _attach(client, etype, name, arn):
    getattr(client, 'attach_{}_policy'.format(etype.lower()))(**{etype + 'Name': name, 'PolicyArn': arn})


def attach_policy(config, params):
    client = _get_iam_client(config, params)
    etype, name = _entity(params)
    arns = _to_list(params.get('policy_arns'))
    if not arns:
        raise ConnectorError('Parameter [Policy ARNs] is required')
    for arn in arns:
        _attach(client, etype, name, arn)
    return _ok('Attached {} policy(ies) to {} {}'.format(len(arns), etype, name),
               EntityType=etype, EntityName=name, PolicyArns=arns)


def detach_policy(config, params):
    client = _get_iam_client(config, params)
    etype, name = _entity(params)
    arns = _to_list(params.get('policy_arns'))
    if not arns:
        raise ConnectorError('Parameter [Policy ARNs] is required')
    for arn in arns:
        getattr(client, 'detach_{}_policy'.format(etype.lower()))(**{etype + 'Name': name, 'PolicyArn': arn})
    return _ok('Detached {} policy(ies) from {} {}'.format(len(arns), etype, name),
               EntityType=etype, EntityName=name, PolicyArns=arns)


def list_attached_policies(config, params):
    client = _get_iam_client(config, params)
    etype, name = _entity(params)
    low = etype.lower()
    kw = {etype + 'Name': name}
    return _jsonable({
        'EntityType': etype,
        'EntityName': name,
        'AttachedPolicies': _paginate(client, 'list_attached_{}_policies'.format(low), 'AttachedPolicies', **kw),
        'InlinePolicyNames': _paginate(client, 'list_{}_policies'.format(low), 'PolicyNames', **kw),
    })


def attach_deny_all_policy(config, params):
    client = _get_iam_client(config, params)
    etype, name = _entity(params)
    arn = _deny_all_arn(config, params)
    _attach(client, etype, name, arn)
    return _ok('Deny-all policy {} attached to {} {}'.format(arn, etype, name),
               EntityType=etype, EntityName=name, PolicyArn=arn)


def set_permissions_boundary(config, params):
    client = _get_iam_client(config, params)
    etype = _require(params, 'entity_type', 'Entity Type')
    if etype not in ('User', 'Role'):
        raise ConnectorError('Permissions boundary supports User or Role only')
    name = _require(params, 'entity_name', 'Entity Name')
    arn = _require(params, 'policy_arn', 'Policy ARN')
    getattr(client, 'put_{}_permissions_boundary'.format(etype.lower()))(
        **{etype + 'Name': name, 'PermissionsBoundary': arn})
    return _ok('Permissions boundary set on {} {}'.format(etype, name),
               EntityType=etype, EntityName=name, PolicyArn=arn)


def remove_permissions_boundary(config, params):
    client = _get_iam_client(config, params)
    etype = _require(params, 'entity_type', 'Entity Type')
    if etype not in ('User', 'Role'):
        raise ConnectorError('Permissions boundary supports User or Role only')
    name = _require(params, 'entity_name', 'Entity Name')
    getattr(client, 'delete_{}_permissions_boundary'.format(etype.lower()))(**{etype + 'Name': name})
    return _ok('Permissions boundary removed from {} {}'.format(etype, name), EntityType=etype, EntityName=name)


def get_credential_report(config, params):
    client = _get_iam_client(config, params)
    sleep_seconds = float(params.get('sleep_seconds') if params.get('sleep_seconds') not in (None, '') else 3)
    max_retries = int(params.get('max_retries') if params.get('max_retries') not in (None, '') else 10)
    for attempt in range(max_retries + 1):
        state = client.generate_credential_report().get('State')
        if state == 'COMPLETE':
            break
        if attempt < max_retries:
            time.sleep(sleep_seconds)
    else:
        raise ConnectorError('Credential report is not ready after {} retries (sleep {}s). '
                             'Increase Max Retries or Sleep Seconds and try again.'.format(max_retries, sleep_seconds))
    report = client.get_credential_report()
    content = report['Content'].decode('utf-8')
    rows = list(csv.DictReader(io.StringIO(content)))
    names = _to_list(params.get('user_names'))
    if names:
        rows = [r for r in rows if r.get('user') in names]
    return _jsonable({'GeneratedTime': report.get('GeneratedTime'), 'Count': len(rows), 'Users': rows})


# --------------------------------------------------------------------------- composite
def isolate_user(config, params):
    client = _get_iam_client(config, params)
    name = _require(params, 'user_name', 'User Name')
    arn = _deny_all_arn(config, params)
    result = {'UserName': name, 'Steps': []}
    client.get_user(UserName=name)  # fail fast when the user does not exist
    _attach(client, 'User', name, arn)
    result['Steps'].append({'step': 'Attach deny-all policy', 'policy_arn': arn, 'status': 'Success'})
    changed = _call(client.delete_login_profile, UserName=name) is not None
    result['Steps'].append({'step': 'Disable console login', 'status': 'Success', 'changed': changed})
    for key in _paginate(client, 'list_access_keys', 'AccessKeyMetadata', UserName=name):
        client.update_access_key(UserName=name, AccessKeyId=key['AccessKeyId'], Status='Inactive')
        result['Steps'].append({'step': 'Inactive access key', 'access_key_id': key['AccessKeyId'],
                                'status': 'Success'})
    result.update({'status': 'Success', 'message': 'User {} isolated'.format(name)})
    return result


# --------------------------------------------------------------------------- health
def check_health(config):
    try:
        if config.get('config_type') == 'IAM Role':
            if _get_temp_credentials(config):
                return True
            raise ConnectorError('Invalid Role. Please verify the role is associated to your instance.')
        client = boto3.client('sts', region_name=_get_region(config),
                              aws_access_key_id=config.get('aws_access_key'),
                              aws_secret_access_key=config.get('aws_secret_access_key'),
                              endpoint_url=_endpoint_url(config))
        client.get_caller_identity()
        return True
    except Exception as err:
        logger.exception(err)
        raise ConnectorError(err)


def _get_cloudtrail_client(config, params):
    """CloudTrail client for get_events; the same credentials and API Base URL (override)."""
    try:
        return _get_session(config, params).client('cloudtrail', endpoint_url=_endpoint_url(config))
    except Exception as err:
        logger.exception(err)
        raise ConnectorError(err)


def get_events(config, params):
    """Recent IAM-related management events from AWS CloudTrail (LookupEvents).

    Optionally narrowed to one principal with User Name (a ResourceName lookup attribute).
    Each event's CloudTrailEvent JSON document is parsed into an object."""
    client = _get_cloudtrail_client(config, params)
    limit = params.get('max_results')
    try:
        limit = min(max(int(limit), 1), 50) if limit not in (None, '') else 50
    except (TypeError, ValueError):
        raise ConnectorError('Parameter [Max Results] must be an integer between 1 and 50')
    kwargs = {'MaxResults': limit}
    name = params.get('user_name')
    if name:
        kwargs['LookupAttributes'] = [{'AttributeKey': 'ResourceName', 'AttributeValue': str(name).strip()}]
    events = []
    token = None
    while True:
        page = client.lookup_events(**kwargs, **({'NextToken': token} if token else {}))
        events.extend(page.get('Events', []))
        token = page.get('NextToken')
        if not token or len(events) >= 200:
            break
    for event in events:
        detail = event.get('CloudTrailEvent')
        if isinstance(detail, str):
            try:
                event['CloudTrailEvent'] = json.loads(detail)
            except ValueError:
                pass
    return _jsonable({'Events': events, 'Count': len(events)})


aws_iam_operations = {
    'list_users': list_users,
    'get_user': get_user,
    'delete_user': delete_user,
    'disable_console_login': disable_console_login,
    'enable_console_login': enable_console_login,
    'list_access_keys': list_access_keys,
    'inactive_access_key': inactive_access_key,
    'activate_access_key': activate_access_key,
    'delete_access_key': delete_access_key,
    'create_access_key': create_access_key,
    'list_mfa_devices': list_mfa_devices,
    'deactivate_mfa_device': deactivate_mfa_device,
    'list_roles': list_roles,
    'get_role': get_role,
    'delete_role': delete_role,
    'list_groups': list_groups,
    'get_group': get_group,
    'list_groups_for_user': list_groups_for_user,
    'add_user_to_group': add_user_to_group,
    'remove_user_from_group': remove_user_from_group,
    'attach_policy': attach_policy,
    'detach_policy': detach_policy,
    'list_attached_policies': list_attached_policies,
    'attach_deny_all_policy': attach_deny_all_policy,
    'set_permissions_boundary': set_permissions_boundary,
    'remove_permissions_boundary': remove_permissions_boundary,
    'get_credential_report': get_credential_report,
    'isolate_user': isolate_user,
    'get_events': get_events,
}
