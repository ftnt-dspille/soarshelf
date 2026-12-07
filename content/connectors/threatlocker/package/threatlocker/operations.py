"""
Copyright start
MIT License
Copyright (c) 2026 Fortinet Inc
Copyright end
"""

import json
import time
from datetime import datetime, timedelta, timezone

import requests
from connectors.core.connector import get_logger, ConnectorError

from .constants import (
    API_HOST_TEMPLATE,
    API_PATH,
    AUTH_API_TOKEN,
    AUTH_OAUTH_2,
    AUTH_TYPES,
    CONNECTOR_NAME,
    CONNECTOR_VERSION,
    DEFAULT_PAGE_SIZE,
    ERROR_MESSAGES,
    MAX_PAGES,
    MAX_PAGE_SIZE,
    PERMISSIONS_HINT,
    TOKEN_ERROR_HINTS,
    TOKEN_EXPIRY_SKEW_SECONDS,
    TOKEN_PATH,
)

logger = get_logger(CONNECTOR_NAME)

try:
    from connectors.core.utils import update_connnector_config
except ImportError:  # pragma: no cover
    try:
        from connectors.core.connector import update_connnector_config
    except ImportError:  # pragma: no cover - local dev / unit tests
        update_connnector_config = None

try:
    from integrations.crudhub import trigger_ingest_playbook
except ImportError:  # pragma: no cover - local dev / unit tests
    trigger_ingest_playbook = None


def _text(value):
    """Config values as strings, whatever the platform stored them as.

    FortiSOAR stores a numeric-looking 'text' field as an int, and the
    connector then dies on the appliance with "'int' object has no attribute
    'strip'" -- a message that names nothing useful and cannot reproduce
    off-box, where the same values arrive from a JSON file as strings.
    """
    if value is None:
        return ''
    return value if isinstance(value, str) else str(value)


class ThreatLocker(object):
    """Thin REST client over the ThreatLocker PortalAPI.

    Every request carries the ``managedOrganizationId`` header -- the GUID of
    the organization the call acts on -- exactly like the portal does when an
    administrator picks an organization. Two authentication methods exist,
    mirroring what an API user can be created with: a static token, sent
    verbatim in the Authorization header, or an OAuth 2.0 client whose
    short-lived bearer token is minted on demand and cached back onto the
    connector configuration so a scheduled ingestion run does not spend a
    round trip re-minting on every call.
    """

    def __init__(self, config, connector_info=None):
        self.config = config
        self.connector_info = connector_info or {}

        server_url = _text(config.get('server_url')).strip().rstrip('/')
        instance = _text(config.get('instance')).strip().lower()
        if not server_url:
            if not instance:
                raise ConnectorError(
                    'ThreatLocker is not fully configured: set either the '
                    'Instance (the single letter shown in the ThreatLocker '
                    'portal\'s Help popover) or a full Server URL.')
            if len(instance) != 1 or not 'a' <= instance <= 'z':
                raise ConnectorError(
                    'Instance must be a single lowercase letter, got "{}". '
                    'It is the letter shown in the ThreatLocker portal\'s '
                    'Help popover, for example "g" or "b".'.format(
                        _text(config.get('instance')).strip()))
            server_url = API_HOST_TEMPLATE.format(instance=instance)
        if not server_url.startswith('http'):
            server_url = 'https://' + server_url

        self.server_url = server_url
        self.base_url = self.server_url + API_PATH
        self.verify_ssl = config.get('verify_ssl', True)

        auth_type = _text(config.get('auth_type')).strip() or AUTH_API_TOKEN
        if auth_type not in AUTH_TYPES:
            raise ConnectorError('Unknown Authentication Type "{}". Expected one of: {}'.format(
                auth_type, ', '.join(AUTH_TYPES)))
        self.auth_type = auth_type
        self.api_token = _text(config.get('api_token')).strip()
        self.client_id = _text(config.get('client_id')).strip()
        self.client_secret = _text(config.get('client_secret'))

        self.managed_organization_id = _text(config.get('managed_organization_id')).strip()
        if not self.managed_organization_id:
            raise ConnectorError(
                'ThreatLocker is not fully configured: the Organization ID '
                '(managedOrganizationId) is required. It is the GUID shown '
                'in the ThreatLocker portal under Manage > Organizations > '
                '<organization> > Organization ID, and every PortalAPI '
                'request carries it as a header.')

    # ---------------------------------------------------------------- auth --

    def _token_is_fresh(self):
        expiry = self.config.get('access_token_expiry')
        if not (self.config.get('access_token') and expiry):
            return False
        try:
            return float(expiry) - TOKEN_EXPIRY_SKEW_SECONDS > time.time()
        except (TypeError, ValueError):
            return False

    def _mint_access_token(self):
        if not (self.client_id and self.client_secret):
            raise ConnectorError(
                'ThreatLocker is not fully configured: both Client ID and '
                'Client Secret are required to request an OAuth token.')
        payload = {
            'grant_type': 'client_credentials',
            'client_id': self.client_id,
            'client_secret': self.client_secret,
        }
        logger.info('Requesting a ThreatLocker access token from %s', self.server_url)
        try:
            response = requests.post(
                self.server_url + TOKEN_PATH, data=payload,
                headers={'Content-Type': 'application/x-www-form-urlencoded',
                         'Accept': 'application/json'},
                verify=self.verify_ssl, timeout=60)
        except requests.exceptions.SSLError:
            raise ConnectorError(ERROR_MESSAGES['ssl_error'])
        except requests.exceptions.Timeout:
            raise ConnectorError(ERROR_MESSAGES['time_out'])
        except Exception as err:
            raise ConnectorError(
                'Could not reach the ThreatLocker token endpoint: {}'.format(err))

        body = _safe_text(response)
        if response.status_code != 200:
            raise ConnectorError('Could not obtain a ThreatLocker access token [{}]: {}{}'.format(
                response.status_code, body, _token_hint(body)))

        try:
            data = response.json()
        except ValueError:
            raise ConnectorError(
                'The ThreatLocker token endpoint returned a non-JSON response: {}'.format(body))

        access_token = data.get('access_token')
        if not access_token:
            raise ConnectorError('ThreatLocker returned no access_token: {}{}'.format(
                body, _token_hint(body)))

        updated = {
            'access_token': access_token,
            'access_token_expiry': time.time() + float(data.get('expires_in') or 3600),
        }
        self.config.update(updated)
        self._persist_config(updated)
        return access_token

    def _persist_config(self, updated):
        """Cache the minted token back onto the connector configuration."""
        update = update_connnector_config
        if not update:
            return
        config_id = self.config.get('config_id')
        if not config_id:
            # Off-box, or an operation invoked without a stored configuration.
            logger.info('No config_id on the configuration; the token will not be cached')
            return
        self.config.update(updated)
        try:
            update(
                self.connector_info.get('connector_name') or CONNECTOR_NAME,
                self.connector_info.get('connector_version') or CONNECTOR_VERSION,
                self.config,
                config_id,
            )
        except Exception as err:
            # Not fatal for THIS call -- the token in hand still works -- but
            # every subsequent operation will re-mint, so it is worth a
            # warning rather than a debug line.
            logger.warning('Could not cache the ThreatLocker access token, so every '
                           'operation will re-mint one: {}'.format(err))

    def _authorization(self):
        if self.auth_type == AUTH_OAUTH_2:
            token = self.config.get('access_token') if self._token_is_fresh() \
                else self._mint_access_token()
            return 'Bearer {}'.format(token)
        # Static API user token: the documented usage is the raw token value in
        # the Authorization header (Postman's "API Key" auth type), with no
        # Bearer prefix.
        if not self.api_token:
            raise ConnectorError(
                'ThreatLocker is not fully configured: the API Token is required '
                'when the Authentication Type is API Token (Static).')
        return self.api_token

    def _headers(self, extra=None, org_id=None):
        headers = {
            'Accept': 'application/json',
            'Authorization': self._authorization(),
            'managedOrganizationId': self.managed_organization_id,
        }
        # The API user acts on its own organization by default; an operation
        # that targets a child organization passes that organization GUID as
        # an OverrideManagedOrganizationId, which is how the portal serves the
        # organization picker.
        if org_id:
            headers['OverrideManagedOrganizationId'] = org_id
        if extra:
            headers.update(extra)
        return headers

    # ------------------------------------------------------------- request --

    def make_request(self, endpoint, method='GET', params=None, body=None,
                     headers=None, retry_auth=True, org_id=None):
        url = endpoint if endpoint.startswith('http') else self.base_url + endpoint
        extra = dict(headers or {})
        kwargs = {}
        if body is not None:
            extra.setdefault('Content-Type', 'application/json')
            kwargs['data'] = json.dumps(body)

        try:
            response = requests.request(method, url, params=params,
                                        headers=self._headers(extra, org_id=org_id),
                                        verify=self.verify_ssl, timeout=120, **kwargs)
        except requests.exceptions.SSLError:
            raise ConnectorError(ERROR_MESSAGES['ssl_error'])
        except requests.exceptions.Timeout:
            raise ConnectorError(ERROR_MESSAGES['time_out'])
        except ConnectorError:
            # _headers() raises this when minting fails, and its message
            # already names the real cause. Re-wrapping it as 'Request to
            # ThreatLocker failed' buries the one sentence the operator needs.
            raise
        except Exception as err:
            raise ConnectorError('Request to ThreatLocker failed: {}'.format(err))

        if response.status_code == 401 and retry_auth:
            # An OAuth token can expire early or be revoked; mint a fresh one
            # and retry exactly once. A static token cannot be refreshed from
            # here -- the operator must create a new API user -- so for that
            # auth type the plain 401 error, not a retry, is the answer.
            if self.auth_type == AUTH_OAUTH_2:
                logger.info('ThreatLocker returned 401; minting a new token and retrying once')
                self.config.pop('access_token_expiry', None)
                self._mint_access_token()
                return self.make_request(endpoint, method=method, params=params, body=body,
                                         headers=headers, retry_auth=False, org_id=org_id)

        if response.ok:
            if not response.content:
                # The state-changing endpoints answer 200/204 with no body.
                return {'status': 'Success'}
            try:
                return response.json()
            except ValueError:
                return {'status': 'Success', 'response': _safe_text(response)}

        message = ERROR_MESSAGES.get(response.status_code, 'Request failed')
        detail = _error_detail(response)
        if response.status_code == 403 and not detail:
            message += PERMISSIONS_HINT
        raise ConnectorError('{} [{}]: {}'.format(
            message, response.status_code, detail))

    # ---------------------------------------------------------- pagination --

    def _unwrap_page(self, response):
        """Pull rows out of whatever wrapper the search endpoint used.

        ThreatLocker's documented page shape is an object carrying
        pageNumber/pageSize/totalCount and the rows under a `data` key, but
        some GETs answer a bare JSON array. Both are accepted; anything else
        is surfaced whole rather than guessed at, so a shape change on their
        side reads as a loud error instead of an operation returning
        `['data', 'totalCount']` -- the dictionary's keys -- as records.
        """
        if isinstance(response, list):
            return response
        if isinstance(response, dict):
            rows = response.get('data')
            if not isinstance(rows, list):
                # Candidates seen in the portal API surface; unknown wrappers
                # must not be silently iterated.
                rows = response.get('results')
            if isinstance(rows, list):
                return rows
            if rows is None and 'totalCount' in response:
                # A legitimately empty page object.
                return []
        raise ConnectorError(
            'Unexpected response shape from ThreatLocker: expected a page '
            'object with a "data" list or a bare list, got: {}'.format(
                json.dumps(response)[:300] if not isinstance(response, list)
                else 'a list'))

    def _rows_from(self, params, page_number, page_size):
        """Return rows for one page plus whether another page may exist.

        `params` holds the method-specific page parameter names: POST search
        bodies carry pageNumber/pageSize inside the JSON body, while a few GETs
        expect them as query parameters.
        """
        if params.get('in_body'):
            body = dict(params.get('body') or {})
            body[params.get('page_key', 'pageNumber')] = page_number
            body[params.get('size_key', 'pageSize')] = page_size
            response = self.make_request(
                params['endpoint'], method=params.get('method', 'POST'),
                body=_build(body), org_id=params.get('org_id'))
        else:
            query = dict(params.get('query') or {})
            query[params.get('page_key', 'pageNumber')] = page_number
            query[params.get('size_key', 'pageSize')] = page_size
            response = self.make_request(
                params['endpoint'], method=params.get('method', 'GET'),
                params=_build_params(query), org_id=params.get('org_id'))
        rows = self._unwrap_page(response)
        more = len(rows) >= page_size
        return rows, more

    def paginate(self, params, max_records):
        """Walk a pageNumber/pageSize search until max_records or a short page.

        ThreatLocker pages on plain integers -- there is no cursor token and
        no total-count guarantee, so the walk stops on the first page that
        comes back short. A missing `resultCollection` key in a page would
        otherwise loop MAX_PAGES times pulling the same emptiness.
        """
        page_size = min(MAX_PAGE_SIZE, int(max_records or DEFAULT_PAGE_SIZE))
        page_size = max(page_size, 1)
        collected = []
        original_params = dict(params or {})
        for page_number in range(1, MAX_PAGES + 1):
            rows, more = self._rows_from(params=original_params,
                                          page_number=page_number, page_size=page_size)
            if not rows:
                break
            collected.extend(rows)
            if not more or len(collected) >= max_records:
                break
        else:
            logger.warning('Stopped after %s pages; results may be truncated.', MAX_PAGES)
        return collected[:max_records]


# --------------------------------------------------------------- helpers --

def _safe_text(response):
    try:
        return response.text[:1000]
    except Exception:
        return ''


def _error_detail(response):
    """Pull the human-readable cause out of a ThreatLocker error body.

    ThreatLocker's documented error body is an object with a `message`, but
    an API-fronting gateway contributes ASP.NET shapes too ("title" +
    "detail"), and malformed parameter posts answer "errors" -- so each key is
    tried in turn before falling back to the raw text. Verified against the
    documented shapes only; see COVERAGE.md.
    """
    text = _safe_text(response)
    try:
        data = response.json()
    except ValueError:
        return text
    if not isinstance(data, dict):
        return text
    for key in ('message', 'error', 'detail', 'error_description', 'title'):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return value
    errors = data.get('errors')
    if isinstance(errors, dict) and errors:
        return '; '.join('{}: {}'.format(k, v) for k, v in list(errors.items())[:5])
    return text or json.dumps(data)[:300]


def _token_hint(body):
    for needle, hint in TOKEN_ERROR_HINTS.items():
        if needle in (body or ''):
            return ' -- {}'.format(hint)
    return ''


def _client(config, kwargs):
    return ThreatLocker(config, connector_info=(kwargs or {}).get('connector_info'))


def _build_params(params):
    return {k: v for k, v in (params or {}).items()
            if v is not None and v != '' and v != {} and v != []}


def _build(body):
    return {k: v for k, v in (body or {}).items()
            if v is not None and v != '' and v != {} and v != []}


def _require(params, name, label):
    value = params.get(name)
    if value in (None, '', [], {}):
        raise ConnectorError('{} is required.'.format(label))
    return value


def _guid(params, name, label):
    """Pass through the ThreatLocker GUID the operator supplies.

    The endpoint ids are GUIDs, but validating format here buys nothing: an
    all-zero GUID is what the portal itself sends for "no id", and ThreatLocker's
    own error for a truly bad GUID is already clear. What matters is that the
    value is not empty, because several endpoints answer a bare 404 or --
    worse, a wrong record -- when the id is missing.
    """
    return _require(params, name, label)


def _id_list(params, name, label):
    """The list of computer/request ids an endpoint wants as a JSON array."""
    value = _require(params, name, label)
    if isinstance(value, (list, tuple)):
        return [v for v in value if v not in (None, '')]
    return [v.strip() for v in str(value).split(',') if v.strip()]


def _int_or_none(value):
    if value in (None, '', []):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _bool_or(params, name, default=False):
    value = params.get(name)
    if value is None or value == '':
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ('true', 'yes', '1', 'on')


def _org_id(config, params):
    """The organization GUID an update targets: the `org_id` parameter when
    present (a child organization), otherwise the configuration's own."""
    return _text(params.get('org_id')).strip() or \
        _text(config.get('managed_organization_id')).strip()


def _computer_details(config, params, name='computer_ids'):
    """The computerDetailDtos arrays every computer update endpoint takes.

    Each entry needs the computer GUID and the organization GUID it lives
    under, which is how the portal posts updates for a picked set of rows.
    """
    org_id = _org_id(config, params)
    return [{'computerId': cid, 'organizationId': org_id}
            for cid in _id_list(params, name, 'Computer IDs')]


def _max_records(params, default=DEFAULT_PAGE_SIZE):
    value = _int_or_none(params.get('max_records'))
    if value is None or value <= 0:
        return default
    return value


def _iso(value):
    """Best-effort datetime to ISO 8601; ThreatLocker takes date-time strings."""
    if value in (None, ''):
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    return str(value)


def _post_pages(config, params, kwargs, endpoint, base_body, max_records):
    client = _client(config, kwargs)
    return client.paginate({
        'endpoint': endpoint,
        'in_body': True,
        'body': base_body,
        'org_id': params.get('org_id'),
    }, max_records)


def _get_pages(config, params, kwargs, endpoint, query, max_records):
    client = _client(config, kwargs)
    return client.paginate({
        'endpoint': endpoint,
        'in_body': False,
        'method': 'GET',
        'query': query,
        'org_id': params.get('org_id'),
    }, max_records)


# ------------------------------------------------------------- computers --

def get_computers(config, params, **kwargs):
    """Search computers managed by (or children of) the configured organization."""
    body = _build({
        'searchText': params.get('search_text'),
        'computerGroup': params.get('computer_group_id'),
        'action': params.get('action'),
        'kindOfAction': params.get('kind_of_action'),
        'childOrganizations': _bool_or(params, 'include_child_organizations'),
        'showLastCheckIn': _bool_or(params, 'show_last_check_in'),
        'showDeleted': _bool_or(params, 'show_deleted'),
        'orderBy': params.get('order_by'),
        'isAscending': _bool_or(params, 'is_ascending', True),
    })
    rows = _post_pages(config, params, kwargs,
                       '/Computer/ComputerGetByAllParameters', body, _max_records(params))
    return {'count': len(rows), 'computers': rows}


def get_computer(config, params, **kwargs):
    computer_id = _guid(params, 'computer_id', 'Computer ID')
    client = _client(config, kwargs)
    return client.make_request('/Computer/ComputerGetForEditById',
                               params={'computerId': computer_id},
                               org_id=params.get('org_id'))


def get_computer_checkins(config, params, **kwargs):
    computer_id = _guid(params, 'computer_id', 'Computer ID')
    body = _build({
        'computerId': computer_id,
        'hideHeartbeat': _bool_or(params, 'hide_heartbeat'),
        'showTotalCount': True,
    })
    rows = _post_pages(config, params, kwargs,
                       '/ComputerCheckin/ComputerCheckinGetByParameters', body,
                       _max_records(params))
    return {'count': len(rows), 'checkins': rows}


def get_online_devices(config, params, **kwargs):
    query = _build_params({
        'orderBy': params.get('order_by'),
        'isAscending': _bool_or(params, 'is_ascending', True),
    })
    rows = _get_pages(config, params, kwargs,
                      '/OnlineDevices/OnlineDevicesGetByParameters', query,
                      _max_records(params))
    return {'count': len(rows), 'devices': rows}


def get_agent_versions(config, params, **kwargs):
    client = _client(config, kwargs)
    return client.make_request(
        '/Computer/ComputerGetThreatlockerVersions',
        params=_build_params({
            'includeChildOrganizations': _bool_or(params, 'include_child_organizations'),
        }),
        org_id=params.get('org_id'))


def update_computer(config, params, **kwargs):
    """Update the editable fields of one computer record.

    Only the fields the caller sets are sent; ThreatLocker's updates are
    merges on the record, unlike NinjaOne ticket updates where a partial body
    blanks the rest.
    """
    body = _build({
        'computerId': _guid(params, 'computer_id', 'Computer ID'),
        'name': params.get('name'),
        'computerGroupId': params.get('computer_group_id'),
        'useProxyServer': _bool_or(params, 'use_proxy_server'),
        'proxyURL': params.get('proxy_url'),
        'proxyServerOption': params.get('proxy_server_option'),
        'proxyUrlEntry': params.get('proxy_url_entry'),
        'aliases': _id_list(params, 'aliases', 'Aliases') or None,
    })
    client = _client(config, kwargs)
    return client.make_request('/Computer/ComputerUpdateForEdit', method='PATCH',
                               body=body, org_id=params.get('org_id'))


def restart_agents(config, params, **kwargs):
    """Ask the ThreatLocker service on the listed computers to restart.

    This restarts the agent service, not the operating system -- it is the
    portal's "Restart Service" action. The endpoint takes the computer list
    and answers with no body: it is a submitted request, not a completed one.
    """
    body = _computer_details(config, params)
    client = _client(config, kwargs)
    return client.make_request('/Computer/ComputerUpdateShouldRestartByIds',
                               method='POST', body=body, org_id=params.get('org_id'))


def restart_agents_organization(config, params, **kwargs):
    """Restart the ThreatLocker agent service across the whole organization.

    The endpoint takes a bare boolean body (no computer list) and acts on the
    managed organization -- plan the blast radius before calling it.
    """
    client = _client(config, kwargs)
    return client.make_request('/Computer/ComputerUpdateShouldRestartByOrganization',
                               method='POST', body=True, org_id=params.get('org_id'))


def disable_protection(config, params, **kwargs):
    """Put computers into maintenance mode for a window of time.

    ThreatLocker calls this "disable protection": allowlisting stops denying,
    for the listed computers, from startDate to endDate and (optionally) ends
    early should the named application exit. ThreatLocker refuses windows
    shorter than five minutes, so a near-term start yields an API error -- it
    comes back verbatim.
    """
    body = _build({
        'computerDetailDtos': _computer_details(config, params),
        'startDate': _iso(_require(params, 'start_date', 'Start Date')),
        'endDate': _iso(_require(params, 'end_date', 'End Date')),
        'maintenanceModeType': _int_or_none(params.get('maintenance_mode_type')),
        'applicationId': params.get('application_id'),
        'permitEnd': _bool_or(params, 'permit_end'),
    })
    client = _client(config, kwargs)
    return client.make_request('/Computer/ComputerDisableProtection',
                               method='POST', body=body, org_id=params.get('org_id'))


def enable_protection(config, params, **kwargs):
    """Take computers out of maintenance mode and resume allowlisting."""
    body = _build({'computerDetailDtos': _computer_details(config, params)})
    client = _client(config, kwargs)
    return client.make_request('/Computer/ComputerEnableProtection',
                               method='POST', body=body, org_id=params.get('org_id'))


def rescan_baseline(config, params, **kwargs):
    """Trigger a baseline rescan for the listed computers.

    `enable_learning` runs the rescan in learning mode: files found during
    the scan are added to the baseline policy instead of merely reported.
    """
    body = _build({
        'computerDetailDtos': _computer_details(config, params),
        'enableLearning': _bool_or(params, 'enable_learning'),
    })
    client = _client(config, kwargs)
    return client.make_request('/Computer/ComputerUpdateBaselineRescan',
                               method='POST', body=body, org_id=params.get('org_id'))


def update_agent_channel(config, params, **kwargs):
    """Move computers between update channels (for example Stable to Beta)."""
    channel = _int_or_none(params.get('update_channel'))
    if channel is None:
        raise ConnectorError('Update Channel is required.')
    body = _build({
        'computerDetailDtos': _computer_details(config, params),
        'updateChannel': channel,
    })
    client = _client(config, kwargs)
    return client.make_request('/Computer/ComputerUpdateChannel',
                               method='POST', body=body, org_id=params.get('org_id'))


def update_agent_version(config, params, **kwargs):
    """Upgrade the ThreatLocker agent on the listed computers.

    The version is taken from Agent Versions (Get Agent Versions lists what is
    available); pass exactly the strings that operation returns.
    """
    version = _text(params.get('threatlocker_version')).strip()
    if not version:
        raise ConnectorError('ThreatLocker Version is required. Get Agent Versions lists the available versions.')
    body = _build({
        'computerDetailDtos': _computer_details(config, params),
        'threatLockerVersion': version,
        'threatLockerVersionId': params.get('threatlocker_version_id'),
    })
    client = _client(config, kwargs)
    return client.make_request('/Computer/ComputerUpdateThreatlockerVersionByIds',
                               method='POST', body=body, org_id=params.get('org_id'))


def move_computer(config, params, **kwargs):
    """Move computers to a different organization (and optionally group)."""
    body = _build({
        'computerDetailDtos': _computer_details(config, params),
        'targetOrganizationId': _guid(params, 'target_organization_id', 'Target Organization ID'),
        'targetComputerGroupId': params.get('target_computer_group_id'),
        'enableLearningRescan': _bool_or(params, 'enable_learning_rescan'),
    })
    client = _client(config, kwargs)
    return client.make_request('/Computer/ComputerMoveToOtherOrganization',
                               method='POST', body=body, org_id=params.get('org_id'))


def remove_duplicate_computers(config, params, **kwargs):
    """Delete duplicate computer records left behind by re-imaged endpoints.

    The endpoint takes a bare boolean body; the records it deduplicates are
    those ThreatLocker has already flagged as duplicates in the portal.
    """
    client = _client(config, kwargs)
    return client.make_request('/Computer/ComputerRemoveDuplicate',
                               method='POST', body=True, org_id=params.get('org_id'))


# --------------------------------------------------------------- groups --

def get_computer_groups(config, params, **kwargs):
    client = _client(config, kwargs)
    return client.make_request(
        '/ComputerGroup/ComputerGroupGetDropdownByOrganizationId',
        params=_build_params({
            'computerOSType': _int_or_none(params.get('os_type')),
            'hideGlobals': _bool_or(params, 'hide_globals'),
        }),
        org_id=params.get('org_id'))


def get_groups_and_computers(config, params, **kwargs):
    client = _client(config, kwargs)
    return client.make_request(
        '/ComputerGroup/ComputerGroupGetGroupAndComputer',
        params=_build_params({
            'ComputerGroupId': params.get('computer_group_id'),
            'OSType': _int_or_none(params.get('os_type')),
            'IncludeAllComputers': _bool_or(params, 'include_all_computers'),
            'IncludeAllPolicies': _bool_or(params, 'include_all_policies'),
            'IncludeOrganizations': _bool_or(params, 'include_organizations'),
        }),
        org_id=params.get('org_id'))


def get_group_installers(config, params, **kwargs):
    """Installer download URLs for a computer group, keyed by install key."""
    client = _client(config, kwargs)
    return client.make_request(
        '/ComputerGroup/ComputerGroupGetForDownload',
        params={'installKey': _require(params, 'install_key', 'Install Key')},
        org_id=params.get('org_id'))


# ---------------------------------------------------------- maintenance --

def get_maintenance_schedule(config, params, **kwargs):
    computer_id = _guid(params, 'computer_id', 'Computer ID')
    client = _client(config, kwargs)
    return client.make_request(
        '/MaintenanceMode/MaintenanceModeGetByComputerId',
        params={'computerId': computer_id}, org_id=params.get('org_id'))


def add_maintenance_schedule(config, params, **kwargs):
    """Schedule a maintenance-mode window for one computer.

    This is the richer of the two maintenance writers: the window can tie
    itself to a ticket number and notes and -- with ThreatLocker's
    application-automation options -- end itself when a chosen application
    exits (automatic_application). The integer ids are ThreatLocker's own
    dropdown values.
    """
    body = _build({
        'computerId': _guid(params, 'computer_id', 'Computer ID'),
        'startDateTime': _iso(_require(params, 'start_date', 'Start Date')),
        'endDateTime': _iso(_require(params, 'end_date', 'End Date')),
        'maintenanceTypeId': _int_or_none(params.get('maintenance_type_id')),
        'permitEnd': _bool_or(params, 'permit_end'),
        'allUsers': _bool_or(params, 'all_users', True),
        'usersList': _id_list(params, 'users', 'Users') or None,
        'automaticApplication': _bool_or(params, 'automatic_application'),
        'automaticApplicationType': _int_or_none(params.get('automatic_application_type')),
        'ticketNumber': params.get('ticket_number'),
        'notes': params.get('notes'),
    })
    client = _client(config, kwargs)
    return client.make_request('/MaintenanceMode/MaintenanceModeInsert',
                               method='POST', body=body, org_id=params.get('org_id'))


def end_maintenance_for_computer(config, params, **kwargs):
    """End the active maintenance window on a computer ("Enable Protection").

    ThreatLocker's endpoint takes the computer's maintenance record; this
    operation builds it from the required computer id plus whatever optional
    fields are supplied. If ThreatLocker demands the full record as read,
    pass `maintenance_end_date` (and the other optional fields) exactly as Get
    Computer (ComputerGetForEditById) returned them.
    """
    body = _build({
        'computerId': _guid(params, 'computer_id', 'Computer ID'),
        'organizationId': _org_id(config, params),
        'hostname': params.get('hostname'),
        'maintenanceTypeId': _int_or_none(params.get('maintenance_type_id')),
        'maintenanceEndDate': _iso(params.get('maintenance_end_date')),
        'monitorOnlyDateTime': _iso(params.get('monitor_only_date_time')),
    })
    client = _client(config, kwargs)
    return client.make_request('/Computer/ComputerUpdateToFinishMaintenanceMode',
                               method='POST', body=body, org_id=params.get('org_id'))


def update_maintenance_end_date(config, params, **kwargs):
    """Extend (or shorten) a computer's maintenance window's end date."""
    body = _build({
        'computerId': _guid(params, 'computer_id', 'Computer ID'),
        'organizationId': _org_id(config, params),
        'maintenanceEndDate': _iso(_require(params, 'maintenance_end_date',
                                           'Maintenance End Date')),
        'maintenanceTypeId': _int_or_none(params.get('maintenance_type_id')),
    })
    client = _client(config, kwargs)
    return client.make_request(
        '/MaintenanceMode/MaintenanceModeUpdateEndDateTimeForSpecificDate',
        method='POST', body=body, org_id=params.get('org_id'))


# ----------------------------------------------------------- approvals --

def get_approval_requests(config, params, **kwargs):
    """List elevate / permit / storage requests, newest first by default.

    The integer filters (status, request type, tier) are ThreatLocker
    dropdown ids rather than documented constants; leave them blank to page
    through everything and filter in the playbook.
    """
    body = _build({
        'searchText': params.get('search_text'),
        'statusId': _int_or_none(params.get('status_id')),
        'requestTypeId': _int_or_none(params.get('request_type_id')),
        'userApprovalTierLevel': _int_or_none(params.get('user_approval_tier_level')),
        'showCurrentTierOnly': _bool_or(params, 'show_current_tier_only'),
        'showChildOrganizations': _bool_or(params, 'include_child_organizations'),
        'orderBy': params.get('order_by'),
        'isAscending': _bool_or(params, 'is_ascending', True),
    })
    rows = _post_pages(config, params, kwargs,
                       '/ApprovalRequest/ApprovalRequestGetByParameters', body,
                       _max_records(params))
    return {'count': len(rows), 'approval_requests': rows}


def get_approval_request(config, params, **kwargs):
    request_id = _guid(params, 'approval_request_id', 'Approval Request ID')
    client = _client(config, kwargs)
    return client.make_request('/ApprovalRequest/ApprovalRequestGetById',
                               params={'approvalRequestId': request_id},
                               org_id=params.get('org_id'))


def get_pending_approval_count(config, params, **kwargs):
    client = _client(config, kwargs)
    response = client.make_request(
        '/ApprovalRequest/ApprovalRequestGetCount',
        params=_build_params({
            'includeChildOrganizations': _bool_or(params, 'include_child_organizations'),
        }),
        org_id=params.get('org_id'))
    count = response if isinstance(response, int) else (
        (response or {}).get('count') if isinstance(response, dict) else None)
    return {'count': count if isinstance(count, int) else 0, 'raw': response}


def get_permit_application(config, params, **kwargs):
    """The full permit context for a request: file details, matching apps, policies.

    This is what the portal shows on the approval dialog: the hash and path,
    the VirusTotal / System Lookup deep links (when the license includes
    them), the existing matching applications, and the policy conditions
    setting up the permit.
    """
    request_id = _guid(params, 'approval_request_id', 'Approval Request ID')
    client = _client(config, kwargs)
    return client.make_request(
        '/ApprovalRequest/ApprovalRequestGetPermitApplicationById',
        params={'approvalRequestId': request_id}, org_id=params.get('org_id'))


def authorize_permit_request(config, params, **kwargs):
    """Authorize an approval request for a permit (the portal's single Approve).

    The endpoint takes the request GUID and a message; ThreatLocker applies
    the standard permit path (the approve-for-organization / hash-only
    options are in the request's own permit application data).
    """
    body = _build({
        'approvalRequestId': _guid(params, 'approval_request_id', 'Approval Request ID'),
        'message': params.get('message'),
    })
    client = _client(config, kwargs)
    return client.make_request(
        '/ApprovalRequest/ApprovalRequestAuthorizeForPermitById',
        method='POST', body=body, org_id=params.get('org_id'))


def _respond_permit_temporary(config, params, kwargs, approved):
    body = _build({
        'approvalRequestId': _guid(params, 'approval_request_id', 'Approval Request ID'),
        'organizationId': _org_id(config, params),
        'comment': params.get('comment'),
        'isApproved': approved,
        'useBuiltIn': _bool_or(params, 'use_builtin'),
        'appliesToType': _int_or_none(params.get('applies_to_type')),
        'mergeType': _int_or_none(params.get('merge_type')),
    })
    client = _client(config, kwargs)
    return client.make_request(
        '/ApprovalRequest/ApprovalRequestTemporaryPermitApplication',
        method='POST', body=body, org_id=params.get('org_id'))


def approve_permit_temporary(config, params, **kwargs):
    """Temporarily allow a requested application (elevation-style, time-bound)."""
    return _respond_permit_temporary(config, params, kwargs, True)


def reject_permit_temporary(config, params, **kwargs):
    """Close a temporary/requested permit as refused, with a comment."""
    return _respond_permit_temporary(config, params, kwargs, False)


def _update_approval_requests(config, params, kwargs, endpoint, status_fields):
    common = {
        'approvalRequestDtos': [{'approvalRequestId': rid} for rid in
                                 _id_list(params, 'approval_request_ids', 'Approval Request IDs')],
    }
    common.update(status_fields)
    client = _client(config, kwargs)
    return client.make_request(endpoint, method='POST', body=_build(common),
                               org_id=params.get('org_id'))


def reject_approval_requests(config, params, **kwargs):
    return _update_approval_requests(
        config, params, kwargs, '/ApprovalRequest/ApprovalRequestUpdateForReject', {
            'rejectReason': params.get('reject_reason'),
            'responseSubject': params.get('response_subject'),
            'responseReason': params.get('response_reason'),
            'notifyOnResponse': _bool_or(params, 'notify_on_response', True),
        })


def ignore_approval_requests(config, params, **kwargs):
    return _update_approval_requests(
        config, params, kwargs, '/ApprovalRequest/ApprovalRequestUpdateForIgnore', {
            'ignoreSubject': params.get('ignore_subject'),
            'ignoreReason': params.get('ignore_reason'),
            'notifyOnIgnore': _bool_or(params, 'notify_on_ignore', True),
        })


def take_ownership_of_approval_requests(config, params, **kwargs):
    """Assign pending approval requests to the API user.

    The endpoint takes approval-request GUIDs exactly the same way the reject
    and ignore updates do -- with no extra body fields of its own.
    """
    return _update_approval_requests(
        config, params, kwargs,
        '/ApprovalRequest/ApprovalRequestUpdateForTakeOwnership', {})


# ----------------------------------------------------------- action log --

def get_action_logs(config, params, **kwargs):
    """Page through the allowlist Action Log: allow / deny decisions.

    Built for the SOC query "what was blocked, on which host, by which
    policy": the filters are the ones the portal's Action Log search offers.
    `only_true_denies` mirrors the portal's "True Denies" filter, which
    excludes files that were denied but already permitted elsewhere.
    """
    body = _build({
        'actionType': params.get('action_type'),
        'actionTypes': _id_list(params, 'action_types', 'Action Types') or None,
        'hostname': params.get('hostname'),
        'username': params.get('username'),
        'fullPath': params.get('full_path'),
        'deviceType': params.get('device_type'),
        'policyId': params.get('policy_id'),
        'startDate': _iso(params.get('start_date')),
        'endDate': _iso(params.get('end_date')),
        'onlyTrueDenies': _bool_or(params, 'only_true_denies'),
        'showChildOrganizations': _bool_or(params, 'include_child_organizations'),
        'showKnownThreatsOnly': _bool_or(params, 'known_threats_only'),
        'hasPolicyId': _bool_or(params, 'require_policy'),
        'simulateDeny': _bool_or(params, 'simulate_deny'),
        'sortBy': params.get('sort_by'),
        'sortDescending': _bool_or(params, 'sort_descending'),
    })
    rows = _post_pages(config, params, kwargs,
                       '/ActionLog/ActionLogGetByParametersV2', body,
                       _max_records(params, 200))
    return {'count': len(rows), 'action_logs': rows}


def get_action_log_by_id(config, params, **kwargs):
    action_log_id = _guid(params, 'action_log_id', 'Action Log ID')
    client = _client(config, kwargs)
    return client.make_request(
        '/ActionLog/ActionLogGetByIdV2',
        params=_build_params({
            'eActionLogId': action_log_id,
            'sourceTableId': _int_or_none(params.get('source_table_id')),
        }),
        org_id=params.get('org_id'))


def get_action_log_file_history(config, params, **kwargs):
    """Every allowlist decision for one file on one host: the timeline an
    analyst reads before deciding a permit is deserved."""
    query = {
        'hostname': _guid(params, 'hostname', 'Hostname'),
        'fullPath': _guid(params, 'full_path', 'Full Path'),
        'computerId': params.get('computer_id'),
        'sourceTableId': _int_or_none(params.get('source_table_id')),
    }
    rows = _get_pages(config, params, kwargs,
                      '/ActionLog/ActionLogGetAllForFileHistoryV2',
                      _build_params(query), _max_records(params))
    return {'count': len(rows), 'history': rows}


# --------------------------------------------------------- applications --

def get_application(config, params, **kwargs):
    application_id = _guid(params, 'application_id', 'Application ID')
    client = _client(config, kwargs)
    return client.make_request('/Application/ApplicationGetById',
                               params={'applicationId': application_id},
                               org_id=params.get('org_id'))


def list_applications(config, params, **kwargs):
    """The application picker data: known applications for a policy editor."""
    body = _build({
        'organizationId': params.get('organization_id'),
        'osType': _int_or_none(params.get('os_type')),
        'includeBuiltIn': _bool_or(params, 'include_built_in'),
        'searchText': params.get('search_text'),
        'hostName': params.get('host_name'),
        'onlyPermitted': _bool_or(params, 'only_permitted'),
    })
    client = _client(config, kwargs)
    return client.make_request('/Application/ApplicationGetForApplicationOptions',
                               method='POST', body=body, org_id=params.get('org_id'))


def get_matching_applications(config, params, **kwargs):
    """Applications already in the estate matching a file's identifiers.

    Given a hash (or path/fingerprint fields), this is the pre-check before a
    permit: if ThreatLocker already knows the file, the request belongs to
    an existing application entry rather than a new one.
    """
    body = _build({
        'hash': params.get('hash'),
        'sha256': params.get('sha256'),
        'path': params.get('path'),
        'processPath': params.get('process_path'),
        'filename': params.get('filename'),
        'folder': params.get('folder'),
        'cmdLine': params.get('cmd_line'),
        'osType': _int_or_none(params.get('os_type')),
        'approvalRequestId': params.get('approval_request_id'),
    })
    client = _client(config, kwargs)
    return client.make_request('/Application/ApplicationGetMatchingList',
                               method='POST', body=body, org_id=params.get('org_id'))


def get_application_research(config, params, **kwargs):
    application_id = _guid(params, 'application_id', 'Application ID')
    client = _client(config, kwargs)
    return client.make_request('/Application/ApplicationGetResearchDetailsById',
                               params={'applicationId': application_id},
                               org_id=params.get('org_id'))


# -------------------------------------------------------- organizations --

def list_child_organizations(config, params, **kwargs):
    body = _build({
        'searchText': params.get('search_text'),
        'isRemoved': _bool_or(params, 'include_removed'),
        'includeProductBundles': _bool_or(params, 'include_product_bundles'),
        'includeAllChildren': _bool_or(params, 'include_all_children'),
        'orderBy': params.get('order_by'),
        'isAscending': _bool_or(params, 'is_ascending', True),
    })
    rows = _post_pages(config, params, kwargs,
                       '/Organization/OrganizationGetChildOrganizationsByParameters',
                       body, _max_records(params))
    return {'count': len(rows), 'organizations': rows}


def list_move_target_organizations(config, params, **kwargs):
    """Organizations a computer could be moved into (organizational tree)."""
    client = _client(config, kwargs)
    return client.make_request(
        '/Organization/OrganizationGetForMoveComputers',
        params=_build_params({'searchText': params.get('search_text')}),
        org_id=params.get('org_id'))


# -------------------------------------------------------------- policy --

def get_policy(config, params, **kwargs):
    policy_id = _guid(params, 'policy_id', 'Policy ID')
    client = _client(config, kwargs)
    return client.make_request('/Policy/PolicyGetById',
                               params={'policyId': policy_id},
                               org_id=params.get('org_id'))


def get_ringfence_policy(config, params, **kwargs):
    policy_id = _guid(params, 'ringfence_policy_id', 'Ringfence Policy ID')
    client = _client(config, kwargs)
    return client.make_request('/RingfencePolicy/{ringfencePolicyId}'.format(
        ringfencePolicyId=policy_id), org_id=params.get('org_id'))


# ---------------------------------------------------------- system audit --

def get_system_audit(config, params, **kwargs):
    """Page through the portal's System Audit: admin actions and logins."""
    body = _build({
        'searchText': params.get('search_text'),
        'emailAddress': params.get('email_address'),
        'action': params.get('action'),
        'ipAddress': params.get('ip_address'),
        'startDate': _iso(params.get('start_date')),
        'endDate': _iso(params.get('end_date')),
        'viewChildOrganizations': _bool_or(params, 'include_child_organizations'),
    })
    rows = _post_pages(config, params, kwargs,
                       '/SystemAudit/SystemAuditGetByParameters', body,
                       _max_records(params))
    return {'count': len(rows), 'audit_records': rows}


# ----------------------------------------------------------------- tags --

def list_tags(config, params, **kwargs):
    """Tag dropdown options for the organization.

    The operation name carries ThreatLocker's own spelling of the method
    (TagGetDowndownOptionsByOrganizationId) -- the SDK cannot rename it.
    """
    client = _client(config, kwargs)
    return client.make_request(
        '/Tag/TagGetDowndownOptionsByOrganizationId',
        params=_build_params({
            'includeBuiltIns': _bool_or(params, 'include_built_ins'),
            'tagType': _int_or_none(params.get('tag_type')),
        }),
        org_id=params.get('org_id'))


def get_tag(config, params, **kwargs):
    client = _client(config, kwargs)
    return client.make_request('/Tag/TagGetById',
                               params={'tagId': _guid(params, 'tag_id', 'Tag ID')},
                               org_id=params.get('org_id'))


def update_tag(config, params, **kwargs):
    body = _build({
        'tagId': _guid(params, 'tag_id', 'Tag ID'),
        'organizationId': _org_id(config, params),
        'name': params.get('name'),
        'active': _bool_or(params, 'active', True),
        'tagType': _int_or_none(params.get('tag_type')),
    })
    client = _client(config, kwargs)
    return client.make_request('/Tag/TagUpdate', method='POST', body=body,
                               org_id=params.get('org_id'))


# --------------------------------------------- scheduled agent actions --

def list_scheduled_actions(config, params, **kwargs):
    body = _build({
        'searchText': params.get('search_text'),
        'orderBy': params.get('order_by'),
        'isAscending': _bool_or(params, 'is_ascending', True),
        'organizationIds': _id_list(params, 'organization_ids', 'Organization IDs') or None,
        'computerGroupIds': _id_list(params, 'computer_group_ids', 'Computer Group IDs') or None,
    })
    rows = _post_pages(config, params, kwargs,
                       '/ScheduledAgentAction/GetByParameters', body,
                       _max_records(params))
    return {'count': len(rows), 'scheduled_actions': rows}


def create_scheduled_action(config, params, **kwargs):
    """Queue a fleet-wide agent action for ThreatLocker to roll out.

    The agent actions ThreatLocker can schedule for the whole estate (agent
    upgrades, baseline and custom-rule rescans) go through this endpoint:
    the type is ThreatLocker's integer action id, the appliesTo list picks
    the target set, and the update window (start / batch / window times)
    keeps the rollout from touching every endpoint at once.
    """
    body = _build({
        'scheduledType': _require(params, 'scheduled_type', 'Scheduled Type'),
        'scheduledTypePayload': params.get('scheduled_type_payload'),
        'appliesTo': _id_list(params, 'applies_to', 'Applies To') or None,
        'batchAmount': _int_or_none(params.get('batch_amount')),
        'startDate': _iso(params.get('start_date')),
        'windowStartTime': params.get('window_start_time'),
        'windowEndTime': params.get('window_end_time'),
    })
    client = _client(config, kwargs)
    return client.make_request('/ScheduledAgentAction', method='POST', body=body,
                               org_id=params.get('org_id'))


def abort_scheduled_actions(config, params, **kwargs):
    body = _build({
        'scheduledId': params.get('scheduled_id'),
        'appliesTo': _id_list(params, 'applies_to', 'Applies To') or None,
        'abortAll': _bool_or(params, 'abort_all', True),
        'applyAll': _bool_or(params, 'apply_all'),
    })
    client = _client(config, kwargs)
    return client.make_request('/ScheduledAgentAction/Abort', method='POST',
                               body=body, org_id=params.get('org_id'))


def run_scheduled_actions_now(config, params, **kwargs):
    """Bring one scheduled action's run date forward to the current time."""
    body = _build({
        'scheduledId': _require(params, 'scheduled_id', 'Scheduled ID'),
        'appliesTo': _id_list(params, 'applies_to', 'Applies To') or None,
        'applyAll': _bool_or(params, 'apply_all', True),
    })
    client = _client(config, kwargs)
    return client.make_request('/ScheduledAgentAction/Update', method='POST',
                               body=body, org_id=params.get('org_id'))


def get_scheduled_action_applies_to(config, params, **kwargs):
    """The target sets a scheduled action can apply to (locations, groups)."""
    client = _client(config, kwargs)
    return client.make_request(
        '/ScheduledAgentAction/AppliesTo',
        params=_build_params({
            'osType': _int_or_none(params.get('os_type')),
            'includeChildren': _bool_or(params, 'include_children'),
            'searchText': params.get('search_text'),
        }),
        org_id=params.get('org_id'))


# --------------------------------------------------------------- generic --

def invoke_api(config, params, **kwargs):
    """Call any portalapi endpoint on the configured ThreatLocker instance.

    The threat-model reason for a path-only parameter is the same one the
    ThreatConnect connector makes: a full URL here would let a playbook author
    redirect the connector's credentials to an arbitrary host, so the full URL
    is refused and only a path (optionally with a query string) is accepted.
    """
    endpoint = _text(params.get('endpoint')).strip()
    if not endpoint:
        raise ConnectorError('Endpoint is required.')
    if endpoint.startswith('http://') or endpoint.startswith('https://'):
        raise ConnectorError(
            'Endpoint must be a path on the configured ThreatLocker server '
            '(for example /portalapi/Computer/ComputerGetForEditById?computerId=<guid>), '
            'not a full URL. The credentials in this configuration go only '
            'to the configured server.')
    method = _text(params.get('method')).strip().upper() or 'GET'
    if '/' in endpoint:
        path, _, query = endpoint.partition('?')
    else:
        path, query = endpoint, ''
    from urllib.parse import parse_qsl
    query_params = dict(parse_qsl(query)) if query else None
    request_body = params.get('request_body')
    if request_body is not None and not isinstance(request_body, dict):
        # The platform delivers a textparameter as a string, and the endpoint
        # wants an object -- a string body would be a JSON string, not JSON.
        if isinstance(request_body, str) and request_body.strip():
            try:
                request_body = json.loads(request_body)
            except ValueError:
                raise ConnectorError('Request Body must be a JSON object.')
        else:
            raise ConnectorError('Request Body must be a JSON object.')
    client = _client(config, kwargs)
    return client.make_request(path, method=method, params=query_params,
                               body=request_body, org_id=params.get('org_id'))


# ----------------------------------------------------------- ingestion --

def _row_get(row, *names, **default):
    """First present key from `names`, looking one level into a nested dict.

    The Action Log row nests its computer context under a `computer` object
    on some endpoints and flat on others; this keeps the normalization from
    turning into a pile of ternaries. The nested fallback is only read when
    the value there is actually a dict -- a string under `computer` (a plain
    hostname, on the flat shape) must not be `.get`-ed.
    """
    for name in names:
        value = row.get(name)
        if value not in (None, ''):
            return value
    for nested_key in ('computer', 'organization'):
        nested = row.get(nested_key)
        if isinstance(nested, dict):
            for name in names:
                if nested.get(name) not in (None, ''):
                    return nested.get(name)
    return None


def _normalize_action_log(row, org_name=None):
    """Flatten one Action Log row into a mappable finding.

    The Action Log row shape is nested (computer context inside a `computer`
    object, file identifiers under assorted keys), and every ingestion run
    forwards a finding to a playbook; resolving the nesting here once means
    one mapping in the ingestion playbook covers the whole feed.
    """
    action_log_id = _row_get(row, 'actionLogId', 'eActionLogId', 'id', 'actionId')
    return {
        # source_id is stable per row, so an ingested record updates in place
        # instead of duplicating on every scheduled run.
        'source_id': 'actionlog:{}'.format(action_log_id),
        'action_log_id': action_log_id,
        'action': _row_get(row, 'action', 'actionType', 'actionName'),
        'datetime': _epoch_to_iso(_row_get(row, 'datetime', 'dateTime')) or
                    _row_get(row, 'dateTime', 'datetime'),
        'hostname': _row_get(row, 'hostname', 'computerHostname', 'computerName'),
        'computer_id': _row_get(row, 'computerId'),
        'username': _row_get(row, 'username', 'userName'),
        'path': _row_get(row, 'fullPath', 'path'),
        'hash': _row_get(row, 'hash', 'sha256Hash', 'md5Hash'),
        'policy_id': _row_get(row, 'policyId'),
        'organization_name': org_name or _row_get(row, 'organizationName'),
        'is_true_deny': row.get('isTrueDeny') if 'isTrueDeny' in row else None,
        'raw': row,
    }


def fetch_action_log_findings(config, params, **kwargs):
    """Pull Action Log rows (denies by default) as normalized findings.

    This is the scheduled ingestion entry point. `only_true_denies` keeps the
    feed to actual blocks -- a denial of a file that is permitted elsewhere
    is noise, not an alert -- and `lookback_minutes` bounds the window so a
    recurring schedule pulls each event exactly once by starting from the
    last run.
    """
    client = _client(config, kwargs)
    body = {
        'onlyTrueDenies': _bool_or(params, 'only_true_denies', True),
        'showChildOrganizations': _bool_or(params, 'include_child_organizations'),
        'hostname': params.get('hostname'),
        'username': params.get('username'),
        'fullPath': params.get('full_path'),
        'sortBy': params.get('sort_by') or 'datetime',
        'sortDescending': True,
    }
    minutes = _int_or_none(params.get('lookback_minutes'))
    now = datetime.now(timezone.utc)
    if minutes is not None:
        # A lookback window is what a recurring schedule needs: each run pulls
        # from (now - lookback) to now, so events land exactly once and a
        # catch-up run after an outage re-reads the whole gap.
        body['startDate'] = (now - timedelta(minutes=minutes)).isoformat()
        body['endDate'] = now.isoformat()
    else:
        body['startDate'] = _iso(params.get('start_date'))
        body['endDate'] = _iso(params.get('end_date'))

    rows = client.paginate({
        'endpoint': '/ActionLog/ActionLogGetByParametersV2',
        'in_body': True,
        'body': body,
        'org_id': params.get('org_id'),
    }, _max_records(params, 500))
    findings = [_normalize_action_log(r, org_name=params.get('organization_name'))
                for r in rows]

    if params.get('create_pb_id') and trigger_ingest_playbook:
        trigger_ingest_playbook(findings, params['create_pb_id'],
                                parent_env=kwargs.get('env', {}), batch_size=100,
                                dedup_field=params.get('dedup_field') or 'source_id')
        return {'status': 'Success', 'ingested': len(findings)}
    return {'count': len(findings), 'findings': findings}


# --------------------------------------------------------------- health --

def _check_health(config, **kwargs):
    client = _client(config, kwargs)
    try:
        # Cheapest authenticated read that proves the token, the instance and
        # the organization: the pending-approval count answers even on an
        # estate of ten thousand endpoints, because it is a count.
        response = client.make_request(
            '/ApprovalRequest/ApprovalRequestGetCount',
            params={'includeChildOrganizations': False})
    except ConnectorError:
        raise
    except Exception as err:
        raise ConnectorError('Health check failed: {}'.format(err))
    logger.info('ThreatLocker health check succeeded against %s', client.server_url)
    return True


def _epoch_to_iso(epoch):
    """ThreatLocker datetimes are epoch-millis; ISO is what a finding keeps.

    The seconds/millis split is unambiguous in practice: epoch-seconds today are
    around 1.7e9 and no plausible seconds value reaches 1e11 (that would be the
    year 5138), while epoch-millis sit in the low trillions. Anything over the
    1e11 line is divided; anything under is left alone.
    """
    if epoch in (None, '', 0):
        return None
    try:
        value = float(epoch)
        if value > 10 ** 11:  # milliseconds
            value = value / 1000.0
        return datetime.fromtimestamp(value, tz=timezone.utc).isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


operations = {
    # computers
    'get_computers': get_computers,
    'get_computer': get_computer,
    'get_computer_checkins': get_computer_checkins,
    'get_online_devices': get_online_devices,
    'get_agent_versions': get_agent_versions,
    'update_computer': update_computer,
    'restart_agents': restart_agents,
    'restart_agents_organization': restart_agents_organization,
    'disable_protection': disable_protection,
    'enable_protection': enable_protection,
    'rescan_baseline': rescan_baseline,
    'update_agent_channel': update_agent_channel,
    'update_agent_version': update_agent_version,
    'move_computer': move_computer,
    'remove_duplicate_computers': remove_duplicate_computers,
    # groups
    'get_computer_groups': get_computer_groups,
    'get_groups_and_computers': get_groups_and_computers,
    'get_group_installers': get_group_installers,
    # maintenance
    'get_maintenance_schedule': get_maintenance_schedule,
    'add_maintenance_schedule': add_maintenance_schedule,
    'end_maintenance_for_computer': end_maintenance_for_computer,
    'update_maintenance_end_date': update_maintenance_end_date,
    # approvals
    'get_approval_requests': get_approval_requests,
    'get_approval_request': get_approval_request,
    'get_pending_approval_count': get_pending_approval_count,
    'get_permit_application': get_permit_application,
    'authorize_permit_request': authorize_permit_request,
    'approve_permit_temporary': approve_permit_temporary,
    'reject_permit_temporary': reject_permit_temporary,
    'reject_approval_requests': reject_approval_requests,
    'ignore_approval_requests': ignore_approval_requests,
    'take_ownership_of_approval_requests': take_ownership_of_approval_requests,
    # action log
    'get_action_logs': get_action_logs,
    'get_action_log_by_id': get_action_log_by_id,
    'get_action_log_file_history': get_action_log_file_history,
    # applications
    'get_application': get_application,
    'list_applications': list_applications,
    'get_matching_applications': get_matching_applications,
    'get_application_research': get_application_research,
    # organizations
    'list_child_organizations': list_child_organizations,
    'list_move_target_organizations': list_move_target_organizations,
    # policy
    'get_policy': get_policy,
    'get_ringfence_policy': get_ringfence_policy,
    # audit
    'get_system_audit': get_system_audit,
    # tags
    'list_tags': list_tags,
    'get_tag': get_tag,
    'update_tag': update_tag,
    # scheduled agent actions
    'list_scheduled_actions': list_scheduled_actions,
    'create_scheduled_action': create_scheduled_action,
    'abort_scheduled_actions': abort_scheduled_actions,
    'run_scheduled_actions_now': run_scheduled_actions_now,
    'get_scheduled_action_applies_to': get_scheduled_action_applies_to,
    # generic + ingestion
    'invoke_api': invoke_api,
    'fetch_action_log_findings': fetch_action_log_findings,
}
