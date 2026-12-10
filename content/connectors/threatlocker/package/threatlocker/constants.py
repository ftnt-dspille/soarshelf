"""
Copyright start
MIT License
Copyright (c) 2026 Fortinet Inc
Copyright end
"""

CONNECTOR_NAME = 'threatlocker'
CONNECTOR_VERSION = '1.0.0'

# ThreatLocker serves each tenant from an instance identified by a single
# letter, shown in the portal's Help popover. There is no published list of
# instances -- an organization sits on the letter ThreatLocker assigned it
# (US tenants commonly report 'g', the KB articles use 'b') -- so the
# configuration takes the letter (or a full custom server URL) rather than a
# dropdown that would go stale. Getting it wrong does not fail with a helpful
# error: it fails with auth errors against a host that has never heard of the
# organization, so it must be a conscious setting, never a default.
#
# The API host is derived: https://portalapi.<instance>.threatlocker.com and
# every documented endpoint hangs off the /portalapi prefix.
API_HOST_TEMPLATE = 'https://portalapi.{instance}.threatlocker.com'
API_PATH = '/portalapi'
TOKEN_PATH = '/portalapi/OAuth/Token'

# An API user is created in the portal (Settings > API Users) with either a
# static token or an OAuth 2.0 client. Both authenticate through the same
# Authorization header; the static token goes in verbatim and the OAuth flow
# exchanges client_id/client_secret for a short-lived bearer token.
AUTH_API_TOKEN = 'API Token (Static)'
AUTH_OAUTH_2 = 'OAuth 2.0 (Client ID + Client Secret)'
AUTH_TYPES = [AUTH_API_TOKEN, AUTH_OAUTH_2]

# Refresh a little before the server-stated expiry so a long operation does not
# die on a token that lapsed between the freshness check and the call.
TOKEN_EXPIRY_SKEW_SECONDS = 120

# The search endpoints take pageNumber/pageSize in their request body (a few
# GETs take them as query parameters) and return one page at a time. There is
# no next-page cursor: the caller walks pageNumber until a short page.
MAX_PAGE_SIZE = 500
DEFAULT_PAGE_SIZE = 100

# Ceiling on pages a single paginating operation will walk. A filter that
# matches a whole estate can otherwise run until the playbook step times out,
# which surfaces as a dead step rather than as "too much data".
MAX_PAGES = 100

# ThreatLocker does not publish the integer vocabulary for these DTO fields
# (they are portal dropdown ids), so the connector passes the caller's integer
# through untouched rather than inventing labels for numbers it cannot verify.
# AppliesToType / MergeType: TemporaryCompleteApprovalRequest,
# MaintenanceModeType: MaintenanceModeInsertDto, ScheduledType:
# ScheduledAgentActionInsertDto, UpdateChannel: ComputerChannelDto,
# TagType: TagDto.

ERROR_MESSAGES = {
    400: 'Bad Request: the parameters sent to ThreatLocker are invalid.',
    # An expired or revoked API token answers 401. A static token cannot be
    # refreshed -- the operator has to mint a new API user -- so the message
    # says so instead of hinting at a retry that cannot help.
    401: 'Unauthorized: the API token is missing, expired, or revoked.',
    # Deliberately does NOT name a cause. ThreatLocker's API permissions are
    # per-endpoint role permissions assigned to the API user, and a 403 is
    # just as often 'the API role lacks this user role' as anything else.
    # PERMISSIONS_HINT is appended only when the body explains nothing.
    403: 'Forbidden.',
    404: 'Not Found: the requested record does not exist.',
    405: 'Method Not Allowed.',
    409: 'Conflict: the record changed since it was read. Re-read it and retry.',
    415: 'Unsupported Media Type.',
    422: 'Unprocessable Entity: ThreatLocker rejected the request body.',
    429: 'Rate limit exceeded. Slow the ingestion schedule down and retry '
         'after the reset window.',
    500: 'Internal Server Error at ThreatLocker.',
    502: 'Bad Gateway.',
    503: 'Service Unavailable at ThreatLocker.',
    504: 'Gateway Timeout.',
    'time_out': 'The request timed out while trying to connect to ThreatLocker.',
    'ssl_error': 'SSL certificate validation failed.',
}

# Appended to a 403 only when ThreatLocker's body gives no reason of its own.
PERMISSIONS_HINT = (' The API user\'s role may lack the permission this '
                    'operation needs: ThreatLocker assigns permissions per '
                    'endpoint to API user roles, so add the matching user role '
                    'to the API user in Settings > API Users.')

# The OAuth token endpoint answers form-urlencoded auth errors with the
# standard OAuth error codes; invalid_client covers both a wrong client_id
# and a wrong client_secret, and an instance typo down-levels to a plain
# connection or auth failure against a host that has never heard of this
# tenant -- so it gets its own hint.
TOKEN_ERROR_HINTS = {
    'invalid_client':
        'The Client ID or Client Secret is wrong, or the API user was '
        'deleted. In ThreatLocker go to Settings > API Users and re-copy the '
        'credentials. The Client ID/Secret are shown only when the API user '
        'is created or when OAuth credentials are regenerated.',
    'unsupported_grant_type':
        'The API user was created as a static-token user, not an OAuth 2.0 '
        'user. Recreate it with OAuth 2.0, or switch the configuration\'s '
        'Authentication Type to API Token (Static).',
    'unauthorized':
        'The credentials were accepted but the token request was refused. '
        'Confirm the Client ID and Client Secret belong to the same '
        'ThreatLocker API user on the same instance.',
}
