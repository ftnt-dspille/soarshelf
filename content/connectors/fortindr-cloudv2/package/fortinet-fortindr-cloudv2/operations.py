"""
Copyright start
MIT License
Copyright (c) 2026 Fortinet Inc
Copyright end
"""

import requests, json, os
from django.conf import settings
from connectors.core.connector import ConnectorError, get_logger
from .constants import *
from .alert_html import render_alert_html

try:
    from connectors.cyops_utilities.builtins import upload_file_to_cyops
except:
    pass

logger = get_logger('fortinet-fortindr-cloudv2')


class FortiNDR(object):
    def __init__(self, config, *args, **kwargs):
        self.api_key = config.get('api_key')
        self.verify_ssl = config.get('verify_ssl')

    def make_rest_call(self, url, method='GET', data=None, params=None):
        try:
            headers = {
                'Authorization': 'IBToken ' + self.api_key,
                'Content-Type': 'application/json'
            }
            logger.debug("Endpoint {0}".format(url))
            response = requests.request(method, url, data=data, params=params,
                                        headers=headers,
                                        verify=self.verify_ssl)
            logger.debug("response_content {0}:{1}".format(response.status_code, response.content))
            if response.ok or response.status_code == 204:
                logger.info('Successfully got response for url {0}'.format(url))
                if 'json' in str(response.headers):
                    return response.json()
                else:
                    return dict()
            elif response.status_code == 404:
                return {"message": "Not Found"}
            elif response.status_code == 500:
                raise ConnectorError("Internal Server Error")
            else:
                raise ConnectorError("{0}".format(response.content))
        except requests.exceptions.SSLError:
            raise ConnectorError('SSL certificate validation failed')
        except requests.exceptions.ConnectTimeout:
            raise ConnectorError('The request timed out while trying to connect to the server')
        except requests.exceptions.ReadTimeout:
            raise ConnectorError(
                'The server did not send any data in the allotted amount of time')
        except requests.exceptions.ConnectionError:
            raise ConnectorError('Invalid Credentials')
        except Exception as err:
            raise ConnectorError(str(err))



def _lowered(value):
    """Lower-case a select/multiselect value however the playbook passed it.

    Accepts a string (also comma-separated), a list, or a nested list (what an
    ingestion multiselect setting produces). Returns a flat list of non-empty
    lower-case strings.
    """
    out = []
    stack = [value]
    while stack:
        item = stack.pop(0)
        if item is None:
            continue
        if isinstance(item, (list, tuple, set)):
            stack[0:0] = list(item)
        else:
            out.extend(part.strip().lower() for part in str(item).split(',') if part.strip())
    return out


def _lowered_one(value):
    """A single-value filter: one item -> that string; several -> the list; none -> ''."""
    values = _lowered(value)
    if not values:
        return ''
    return values[0] if len(values) == 1 else values


def build_payload(payload):
    payload = {k: v for k, v in payload.items() if v is not None and v != ''}
    return payload


def sensor_cloud_region(config):
    if config.get('cloud_region') == "US Region":
        cloud_region = US_Sensors
    else:
        cloud_region = EU_Sensors
    return cloud_region


def detection_cloud_region(config):
    if config.get('cloud_region') == "US Region":
        cloud_region = US_Detection
    else:
        cloud_region = EU_Detection
    return cloud_region


def annotation_cloud_region(config):
    if config.get('cloud_region') == "US Region":
        cloud_region = US_Annotation
    else:
        cloud_region = EU_Annotation
    return cloud_region


def annotation_bulk_cloud_region(config):
    if config.get('cloud_region') == "US Region":
        cloud_region = US_Annotation_Bulk
    else:
        cloud_region = EU_Annotation_Bulk
    return cloud_region


def entity_cloud_region(config):
    if config.get('cloud_region') == "US Region":
        cloud_region = US_Entity
    else:
        cloud_region = EU_Entity
    return cloud_region


def entity_tracking_cloud_region(config):
    if config.get('cloud_region') == "US Region":
        cloud_region = US_Entity_Tracking
    else:
        cloud_region = EU_Entity_Tracking
    return cloud_region


def get_pcap_tasks(config, params):
    ndr = FortiNDR(config)
    task_uuid = params.pop('task_uuid', '')
    cloud_region = sensor_cloud_region(config)
    if task_uuid:
        endpoint = cloud_region + 'pcaptasks/{0}'.format(task_uuid)
        params = {}
    else:
        endpoint = cloud_region + 'pcaptasks'
        params = build_payload(params)
    response = ndr.make_rest_call(endpoint, params=params)
    return response


def download_pcap_task_file(config, params):
    ndr = FortiNDR(config)
    task_uuid = params.pop('task_uuid')
    cloud_region = sensor_cloud_region(config)
    endpoint = cloud_region + 'pcaptasks/{0}/download/file'.format(task_uuid)
    params = build_payload(params)
    response = ndr.make_rest_call(endpoint, params=params)
    try:
        if response.get('message'):
            return response
    except:
        file_name = response[1]
        path = os.path.join(settings.TMP_FILE_ROOT, file_name)
        logger.error("Path: {0}".format(path))
        with open(path, 'wb') as fp:
            fp.write(response[0])
        attach_response = upload_file_to_cyops(file_path=file_name, filename=file_name,
                                               name=file_name, create_attachment=True)
        return attach_response


def terminate_pcap_task(config, params):
    ndr = FortiNDR(config)
    task_uuid = params.get('task_uuid')
    cloud_region = sensor_cloud_region(config)
    endpoint = cloud_region + 'pcaptasks/{0}/terminate'.format(task_uuid)
    response = ndr.make_rest_call(endpoint, method='PUT', params={})
    if response.get('message'):
        return response
    else:
        return {'message': 'Successfully terminated PCAP task {0}'.format(task_uuid)}


def delete_pcap_task(config, params):
    ndr = FortiNDR(config)
    task_uuid = params.get('task_uuid')
    cloud_region = sensor_cloud_region(config)
    endpoint = cloud_region + 'pcaptasks/{0}'.format(task_uuid)
    response = ndr.make_rest_call(endpoint, method='DELETE', params={})
    if response.get('message'):
        return response
    else:
        return {'message': 'Successfully deleted PCAP task {0}'.format(task_uuid)}


def get_sensors(config, params):
    ndr = FortiNDR(config)
    cloud_region = sensor_cloud_region(config)
    endpoint = cloud_region + 'sensors'
    include = params.get('include')
    params.update({'account_uuid': config.get('account_uuid') if config.get('account_uuid') else ''})
    params.update({'include': _lowered(include) or ''})
    params = build_payload(params)
    response = ndr.make_rest_call(endpoint, params=params)
    return response


def get_devices_with_detection(config, params):
    ndr = FortiNDR(config)
    cloud_region = detection_cloud_region(config)
    endpoint = cloud_region + 'devices'
    status = params.get('status')
    params.update(
        {'account_uuid': params.get('account_uuid') or config.get('account_uuid') or ''})
    params.update({'status': _lowered(status) or ''})
    params.update({'sort_by': SORT_BY.get(params.get('sort_by')) if params.get('sort_by') else ''})
    params.update({'sort_order': SORT_ORDER.get(params.get('sort_order')) if params.get('sort_order') else ''})
    params = build_payload(params)
    response = ndr.make_rest_call(endpoint, params=params)
    return response


def get_telemetry_events(config, params):
    ndr = FortiNDR(config)
    cloud_region = sensor_cloud_region(config)
    endpoint = cloud_region + 'telemetry/events'
    params.update({'account_uuid': config.get('account_uuid') if config.get('account_uuid') else ''})
    params.update({'interval': _lowered_one(params.get('interval'))})
    params.update({'event_type': EVENT_TYPE.get(params.get('event_type')) if params.get('event_type') else ''})
    params.update({'group_by': GROUP_BY.get(params.get('group_by')) if params.get('group_by') else ''})
    params = build_payload(params)
    response = ndr.make_rest_call(endpoint, params=params)
    return response


def get_telemetry_bandwidth(config, params):
    ndr = FortiNDR(config)
    cloud_region = sensor_cloud_region(config)
    endpoint = cloud_region + 'telemetry/network_usage'
    params.update({'interval': Interval.get(params.get('interval')) if params.get('interval') else ''})
    params.update({'sort_order': SORT_ORDER.get(params.get('sort_order')) if params.get('sort_order') else ''})
    params = build_payload(params)
    response = ndr.make_rest_call(endpoint, params=params)
    return response


def get_telemetry_packetstats(config, params):
    ndr = FortiNDR(config)
    cloud_region = sensor_cloud_region(config)
    endpoint = cloud_region + 'telemetry/packetstats'
    params.update({'interval': _lowered_one(params.get('interval'))})
    # The packetstats endpoint groups by sensor_id only.
    group = GROUP_BY.get(params.get('group_by')) if params.get('group_by') else ''
    params.update({'group_by': group if group == 'sensor_id' else ''})
    params = build_payload(params)
    response = ndr.make_rest_call(endpoint, params=params)
    return response


def get_entity_tracking(config, params):
    ndr = FortiNDR(config)
    entity_type, entity_value = params.pop('entity_type'), params.pop('entity_value')
    cloud_region = entity_tracking_cloud_region(config)
    if entity_type == 'IP Address':
        endpoint = cloud_region + 'tracking/ip/{0}'.format(entity_value)
    elif entity_type == 'MAC Address':
        endpoint = cloud_region + 'tracking/mac/{0}'.format(entity_value)
    else:
        endpoint = cloud_region + 'tracking/hostname/{0}'.format(entity_value)
    params.update({'account_uuid': config.get('account_uuid') if config.get('account_uuid') else ''})
    params = build_payload(params)
    response = ndr.make_rest_call(endpoint, params=params)
    return response


def get_entity_summary(config, params):
    ndr = FortiNDR(config)
    cloud_region = entity_cloud_region(config)
    endpoint = cloud_region + '{0}/summary'.format(params.get('entity'))
    response = ndr.make_rest_call(endpoint, params={})
    return response


def get_entity_pdns(config, params):
    ndr = FortiNDR(config)
    cloud_region = entity_cloud_region(config)
    endpoint = cloud_region + '{0}/pdns'.format(params.pop('entity'))
    params.update({'account_uuid': config.get('account_uuid') if config.get('account_uuid') else ''})
    params = build_payload(params)
    response = ndr.make_rest_call(endpoint, params=params)
    return response


def get_detection_events(config, params):
    ndr = FortiNDR(config)
    cloud_region = detection_cloud_region(config)
    endpoint = cloud_region + 'events'
    params = build_payload(params)
    response = ndr.make_rest_call(endpoint, params=params)
    return response


def get_detection_rule_indicators(config, params):
    ndr = FortiNDR(config)
    cloud_region = detection_cloud_region(config)
    endpoint = cloud_region + 'indicators/rule_counts'
    detection_status = params.get('detection_status')
    params.update({'detection_status': _lowered(detection_status) or ['active']})
    params.update({'sort_order': SORT_ORDER.get(params.get('sort_order')) if params.get('sort_order') else ''})
    params = build_payload(params)
    response = ndr.make_rest_call(endpoint, params=params)
    return response


def get_detections(config, params):
    ndr = FortiNDR(config)
    cloud_region = detection_cloud_region(config)
    endpoint = cloud_region + 'detections'
    status, include = params.get('status'), params.get('include')
    params.update({'account_uuid': config.get('account_uuid') if config.get('account_uuid') else ''})
    params.update({'status': _lowered(status) or ['active']})
    params.update({'include': _lowered(include) or ''})
    params.update({'sort_by': SORT_BY.get(params.get('sort_by')) if params.get('sort_by') else ''})
    params.update({'sort_order': SORT_ORDER.get(params.get('sort_order')) if params.get('sort_order') else ''})
    params = build_payload(params)
    response = ndr.make_rest_call(endpoint, params=params)
    return response


def _whole_number(value, label, default=0):
    """Text parameter -> non-negative int; blank -> default; anything else -> ConnectorError."""
    if value is None or str(value).strip() == '':
        return default
    try:
        number = int(str(value).strip())
    except ValueError:
        raise ConnectorError('{0} must be a whole number, got {1!r}'.format(label, value))
    if number < 0:
        raise ConnectorError('{0} must not be negative'.format(label))
    return number


def get_detection_alerts(config, params):
    """One windowed, enriched pull for Data Ingestion.

    Calls get_detections once per window with the rules and indicators included,
    pages through the window, joins each detection to its OWN rule by rule_uuid
    (never rules[0]), and returns a flat list ready for a 1:1 alert mapping.
    """
    ndr = FortiNDR(config)
    endpoint = detection_cloud_region(config) + 'detections'
    max_results = _whole_number(params.get('max_results'), 'Max results') or None
    page_size = _whole_number(params.get('page_size'), 'Page size', 1000)
    base = {
        'account_uuid': config.get('account_uuid') or params.get('account_uuid') or '',
        'status': _lowered(params.get('status')) or ['active'],
        'include': ['rules', 'indicators'],
        'created_start_date': params.get('created_start_date') or '',
        'created_end_date': params.get('created_end_date') or '',
        'sort_by': 'first_seen',
        'sort_order': 'asc',
    }
    if params.get('rule_uuid'):
        base['rule_uuid'] = params.get('rule_uuid')
    if params.get('device_ip'):
        base['device_ip'] = params.get('device_ip')

    detections, rule_index, offset = [], {}, 0
    while True:
        page = dict(base, limit=page_size, offset=offset)
        resp = ndr.make_rest_call(endpoint, params=build_payload(page)) or {}
        for rule in (resp.get('rules') or []):
            if rule.get('uuid'):
                rule_index[rule['uuid']] = rule
        batch = resp.get('detections') or []
        detections.extend(batch)
        offset += len(batch)
        # The cap is checked before the short-page exit: a first page shorter than page_size ends the
        # loop too, and the cap must still apply to it.
        if max_results and len(detections) >= max_results:
            detections = detections[:max_results]
            break
        if len(batch) < page_size:
            break

    portal = (config.get('portal_url') or params.get('portal_url') or '').rstrip('/')
    alerts = [_enrich_detection(d, rule_index, portal) for d in detections]
    return {'alerts': alerts, 'count': len(alerts)}


def classify_ai_hits(detections, domains):
    """Pure classification of detections into Shadow AI hits.

    A detection is a hit when its rule name or category matches an AI rule pattern (matched_on
    'rule'), or when one of its indicator values is one of the AI domains or a subdomain of one
    (matched_on 'indicator'). A detection counts once; rule matches win over indicator matches.
    """
    hits = []
    for det in detections or []:
        text = ' '.join(str(det.get(k) or '') for k in ('rule_name', 'rule_category')).lower()
        pattern = next((p for p in AI_RULE_PATTERNS if p in text), None)
        matched = None
        if pattern:
            matched = ('rule', pattern)
        else:
            for ind in det.get('indicators') or []:
                value = str(ind.get('value') or '').lower().rstrip('.')
                domain = next((d for d in domains if value == d or value.endswith('.' + d)), None)
                if domain:
                    matched = ('indicator', domain)
                    break
        if matched:
            hits.append({
                'detection_uuid': det.get('uuid'),
                'rule_name': det.get('rule_name'),
                'rule_category': det.get('rule_category'),
                'status': det.get('status'),
                'first_seen': det.get('first_seen'),
                'last_seen': det.get('last_seen'),
                'matched_on': matched[0],
                'matched_value': matched[1],
                'username': det.get('username') or '',
                'hostname': det.get('hostname') or '',
            })
    domains_seen = sorted({h['matched_value'] for h in hits if h['matched_on'] == 'indicator'})
    # FortiNDR alert records do not carry the user or host, so the first hit that has them is the source.
    username = next((h['username'] for h in hits if h['username']), '')
    hostname = next((h['hostname'] for h in hits if h['hostname']), '')
    return {'hit_count': len(hits), 'hits': hits[:50], 'truncated': len(hits) > 50,
            'domains_seen': domains_seen, 'username': username, 'hostname': hostname}


def find_ai_service_hits(config, params):
    """Shadow AI correlation: which AI-service detections a device raised in a window.

    One detections call filtered by device_ip (rules and indicators included), classified in
    code by classify_ai_hits. The result always carries source='live'.
    """
    ndr = FortiNDR(config)
    device_ip = str(params.get('device_ip') or '').strip()
    if not device_ip:
        raise ConnectorError('Device IP is required to find AI-service hits')
    domains = [d.lower() for d in (_lowered(params.get('ai_domains')) or [])] or list(AI_SERVICE_DOMAINS)
    query = {
        'account_uuid': config.get('account_uuid') or params.get('account_uuid') or '',
        'device_ip': device_ip,
        'include': ['rules', 'indicators'],
        'created_start_date': params.get('created_start_date') or '',
        'created_end_date': params.get('created_end_date') or '',
        'status': _lowered(params.get('status')) or '',
        'sort_by': 'first_seen',
        'sort_order': 'asc',
        'limit': 1000,
    }
    endpoint = detection_cloud_region(config) + 'detections'
    resp = ndr.make_rest_call(endpoint, params=build_payload(query)) or {}
    detections = resp.get('detections') or []
    result = classify_ai_hits(detections, domains)
    result.update({'device_ip': device_ip, 'source': 'live', 'scanned': len(detections),
                   'page_full': len(detections) >= 1000})
    return result


# FortiNDR rule severity (lower-cased) -> FortiSOAR Severity picklist item.
ALERT_SEVERITY = {'critical': 'Critical', 'high': 'High', 'moderate': 'Medium', 'medium': 'Medium', 'low': 'Low'}
# FortiNDR detection status (lower-cased) -> FortiSOAR AlertStatus picklist item.
ALERT_STATUS = {'active': 'Open', 'resolved': 'Closed'}
DESCRIPTION_INDICATOR_LIMIT = 20
DESCRIPTION_RULE_LIMIT = 800


def _alert_severity(rule_severity):
    return ALERT_SEVERITY.get(str(rule_severity or '').strip().lower(), 'Medium')


def _alert_status(detection_status):
    return ALERT_STATUS.get(str(detection_status or '').strip().lower(), 'Open')


def _alert_name(det, rule):
    target = det.get('hostname') or det.get('device_ip') or 'unknown device'
    return '{0} : {1}'.format(target, rule.get('name') or 'FortiNDR detection')


def _alert_description(det, rule, indicators, mitre):
    shown = ', '.join('{0} {1}'.format(i['type'], i['value']).strip() for i in indicators[:DESCRIPTION_INDICATOR_LIMIT])
    if len(indicators) > DESCRIPTION_INDICATOR_LIMIT:
        shown += ' (+{0} more)'.format(len(indicators) - DESCRIPTION_INDICATOR_LIMIT)
    lines = [
        'FortiNDR Cloud detection: {0}'.format(rule.get('name') or 'unnamed rule'),
        'Device: {0} {1}'.format(det.get('device_ip') or '', det.get('hostname') or '').strip(),
        'User: {0}'.format(det.get('username') or 'none'),
        'Category: {0}. Confidence: {1}. Rule severity: {2}.'.format(
            rule.get('category') or 'unknown', rule.get('confidence') or 'unknown', rule.get('severity') or 'unknown'),
        'Event count: {0}. First seen: {1}. Last seen: {2}.'.format(
            det.get('event_count', 0), det.get('first_seen') or 'unknown', det.get('last_seen') or 'unknown'),
        'MITRE ATT&CK: {0}'.format(', '.join(mitre) or 'none'),
        'Indicators: {0}'.format(shown or 'none'),
    ]
    rule_desc = (rule.get('description') or '').strip()
    if rule_desc:
        lines.append('Rule description: ' + rule_desc[:DESCRIPTION_RULE_LIMIT])
    return '\n'.join(lines)


_RULE_CATEGORY_TO_ALERT_TYPE = (
    ('command and control', 'Command and Control'),
    ('lateral', 'Lateral Movement'),
    ('exfil', 'Data Exfiltration'),
    ('installation', 'Malware'),
    ('discovery', 'Reconnaissance'),
    ('recon', 'Reconnaissance'),
    ('posture', 'Policy Violation'),
)


def _first_indicator(indicators, *types):
    for wanted in types:
        for ind in indicators:
            if ind['type'] == wanted and ind['value'] not in (None, ''):
                return str(ind['value'])
    return ''


def _is_ip(value):
    parts = value.split('.')
    return len(parts) == 4 and all(p.isdigit() and int(p) < 256 for p in parts)


def _epoch(iso):
    """ISO-8601 (with Z) -> epoch seconds, the FortiSOAR datetime format; None when absent or malformed."""
    if not iso:
        return None
    try:
        from datetime import datetime, timezone
        text = str(iso).replace('Z', '+00:00')
        parsed = datetime.fromisoformat(text if '+' in text[10:] else text + '+00:00')
        return int(parsed.astimezone(timezone.utc).timestamp())
    except ValueError:
        return None


def _alert_fields(det, rule, indicators):
    """Values for the FortiSOAR alert fields beyond name/severity/description, classified here so the
    ingestion Create Record stays a plain 1:1 map."""
    category = str(rule.get('category') or '')
    alert_type = 'Other / Unknown'
    for needle, mapped in _RULE_CATEGORY_TO_ALERT_TYPE:
        if needle in category.lower():
            alert_type = mapped
            break
    host = _first_indicator(indicators, 'http:host', 'dns.query', 'dns:query')
    uri = _first_indicator(indicators, 'http:uri.uri')
    domain = host if host and not _is_ip(host) else _first_indicator(indicators, 'dns.query', 'dns:query')
    return {
        'alert_type': alert_type,
        'destination_ip': _first_indicator(indicators, 'dst.ip'),
        'destination_domain': domain,
        'url': ('http://{0}{1}'.format(host, uri) if host and uri.startswith('/') else ''),
        'ip_addresses': sorted({i['value'] for i in indicators if i['type'] in ('dst.ip', 'src.ip')} |
                               ({det['device_ip']} if det.get('device_ip') else set())),
        'first_seen_epoch': _epoch(det.get('first_seen')),
        'last_seen_epoch': _epoch(det.get('last_seen')),
        'created_epoch': _epoch(det.get('created')),
    }


def _enrich_detection(det, rule_index, portal):
    rule = rule_index.get(det.get('rule_uuid'), {}) or {}
    mitre = [a for a in (rule.get('primary_attack_id'), rule.get('secondary_attack_id')) if a]
    indicators = []
    for ind in (det.get('indicators') or []):
        field = ind.get('field') or ''
        for value in (ind.get('values') or []):
            if value is not None and str(value) != '':
                indicators.append({'type': field, 'value': value})
    item = {
        # FortiSOAR-ready fields: the ingestion Create Record maps these 1:1.
        'alert_name': _alert_name(det, rule),
        'severity': _alert_severity(rule.get('severity')),
        'alert_status': _alert_status(det.get('status')),
        'description_text': _alert_description(det, rule, indicators, mitre),
        'mitre_attack_ids_text': ', '.join(mitre),
        'uuid': det.get('uuid'),
        'status': det.get('status'),
        'resolution': det.get('resolution'),
        'created': det.get('created'),
        'updated': det.get('updated'),
        'first_seen': det.get('first_seen'),
        'last_seen': det.get('last_seen'),
        'event_count': det.get('event_count'),
        'account_uuid': det.get('account_uuid'),
        'sensor_id': det.get('sensor_id'),
        'device_ip': det.get('device_ip'),
        'hostname': det.get('hostname'),
        'username': det.get('username'),
        'muted': det.get('muted'),
        'rule_uuid': det.get('rule_uuid'),
        'rule_name': rule.get('name'),
        'rule_category': rule.get('category'),
        'rule_severity': rule.get('severity'),
        'rule_confidence': rule.get('confidence'),
        'rule_description': rule.get('description'),
        'rule_signature': rule.get('query_signature'),
        'mitre_attack_ids': mitre,
        'indicators': indicators,
        'detection_url': (portal + '/detections/detection/' + det.get('uuid')) if (portal and det.get('uuid')) else '',
    }
    item.update(_alert_fields(det, rule, indicators))
    item['description'] = render_alert_html(item)
    return item


def resolve_detection(config, params):
    ndr = FortiNDR(config)
    detection_uuid = params.pop('detection_uuid')
    cloud_region = detection_cloud_region(config)
    endpoint = cloud_region + 'detections/{0}/resolve'.format(detection_uuid)
    raw = params.get('resolution')
    # Known labels map to the API value; anything else is sent as given so a required field never goes missing.
    params.update({'resolution': (Resolution.get(raw, raw) if raw else '')})
    payload = build_payload(params)
    response = ndr.make_rest_call(endpoint, method='PUT', data=json.dumps(payload))
    if response.get('message'):
        return response
    else:
        return {"message": "Successfully resolved detection {0}".format(detection_uuid)}


def get_detection_rules(config, params):
    ndr = FortiNDR(config)
    cloud_region = detection_cloud_region(config)
    endpoint = cloud_region + 'rules'
    severity, confidence, category = params.get('severity'), params.get('confidence'), params.get('category')
    params.update({'account_uuid': config.get('account_uuid') if config.get('account_uuid') else ''})
    params.update({'sort_by': SORT_BY.get(params.get('sort_by')) if params.get('sort_by') else ''})
    params.update({'sort_order': SORT_ORDER.get(params.get('sort_order')) if params.get('sort_order') else ''})
    params.update({'severity': _lowered_one(severity)})
    params.update({'confidence': _lowered_one(confidence)})
    params.update({'category': category if category else ''})
    params = build_payload(params)
    response = ndr.make_rest_call(endpoint, params=params)
    return response


def get_detection_rule_details(config, params):
    ndr = FortiNDR(config)
    rule_uuid = params.pop('rule_uuid')
    cloud_region = detection_cloud_region(config)
    endpoint = cloud_region + 'rules/{0}'.format(rule_uuid)
    params = build_payload(params)
    response = ndr.make_rest_call(endpoint, params=params)
    return response


def get_detection_rule_events(config, params):
    ndr = FortiNDR(config)
    cloud_region = detection_cloud_region(config)
    endpoint = cloud_region + 'rules/{0}/events'.format(params.pop('rule_uuid'))
    params.update({'account_uuid': config.get('account_uuid') if config.get('account_uuid') else ''})
    params = build_payload(params)
    response = ndr.make_rest_call(endpoint, params=params)
    return response


def add_annotation(config, params):
    ndr = FortiNDR(config)
    cloud_region = annotation_cloud_region(config)
    endpoint = cloud_region
    params.update(
        {'account_uuid': params.get('account_uuid') or config.get('account_uuid') or ''})
    data = build_payload(params)
    response = ndr.make_rest_call(endpoint, method="POST", data=json.dumps(data), params={})
    return response


def retrieve_annotations(config, params):
    ndr = FortiNDR(config)
    cloud_region = annotation_cloud_region(config)
    endpoint = cloud_region
    params = build_payload(params)
    response = ndr.make_rest_call(endpoint, params=params)
    return response


def modify_annotation(config, params):
    ndr = FortiNDR(config)
    cloud_region = annotation_cloud_region(config)
    endpoint = cloud_region + '{0}'.format(params.pop('annotation_uuid'))
    data = build_payload(params.get('annotation'))
    response = ndr.make_rest_call(endpoint, method="PUT", data=json.dumps(data), params={})
    return response


def delete_annotation(config, params):
    ndr = FortiNDR(config)
    cloud_region = annotation_cloud_region(config)
    endpoint = cloud_region + '{0}'.format(params.get('annotation_uuid'))
    response = ndr.make_rest_call(endpoint, method="DELETE", params={})
    if response:
        return {"result": "Annotation not found"}
    else:
        return {"result": "Successfully deleted the annotation: {0}".format(params.get('annotation_uuid'))}


def retrieve_annotation_for_entities(config, params):
    ndr = FortiNDR(config)
    cloud_region = annotation_bulk_cloud_region(config)
    endpoint = cloud_region + 'annotation_by_entity'
    data = build_payload(params)
    response = ndr.make_rest_call(endpoint, method="POST", data=json.dumps(data), params={})
    return response


def add_or_replace_entities_to_annotation(config, params):
    ndr = FortiNDR(config)
    cloud_region = annotation_cloud_region(config)
    endpoint = cloud_region + '{0}/entity'.format(params.pop('annotation_uuid'))
    data = {
        "entities": params.pop('entities')
    }
    if 'replace' in params:
        # The API expects the lowercase literal true/false, not Python's True/False.
        params['replace'] = str(bool(params['replace'])).lower()
    response = ndr.make_rest_call(endpoint, method="POST", data=json.dumps(data), params=params)
    return response


def execute_an_api_call(config, params):
    try:
        ndr = FortiNDR(config)
        endpoint = params.get("endpoint")
        headers = {'Content-Type': 'application/json', 'Authorization': 'IBToken ' + ndr.api_key}
        http_method = params.get("method")
        query_params = params.get("query_params") if params.get("query_params") else {}
        payload = json.dumps(params.get("payload")) if params.get("payload") else {}
        logger.debug("Payload: {0}".format(payload))
        response = requests.request(method=http_method, url=endpoint, headers=headers, data=payload, params=query_params, verify=ndr.verify_ssl)
        if response.ok or response.status_code == 204:
            if 'json' in str(response.headers):
                return response.json()
            else:
                return dict()
    except Exception as err:
        logger.exception("{0}".format(str(err)))
        raise ConnectorError("{0}".format(str(err)))


def login(config, params):
    ndr = FortiNDR(config)
    cloud_region = sensor_cloud_region(config)
    endpoint = cloud_region + 'sensors'
    headers = {'Content-Type': 'application/json', 'Authorization': 'IBToken ' + ndr.api_key}
    response = requests.request(method='GET', url=endpoint, headers=headers, verify=ndr.verify_ssl)
    if response.ok:
        return response.json()
    else:
        raise ConnectorError('Invalid Credentials')


def _check_health(config):
    try:
        response = get_sensors(config, params={'account_uuid': config.get('account_uuid')}) if config.get(
            'account_uuid') else login(config, params={})
        if response and response.get("sensors") is not None:
            return True
        else:
            raise ConnectorError('Invalid Account UUID')
    except Exception as err:
        raise ConnectorError("{0}".format(str(err)))



def investigation_cloud_region(config):
    return US_Investigation if config.get('cloud_region') == "US Region" else EU_Investigation


def entity_v2_cloud_region(config):
    return US_EntityV2 if config.get('cloud_region') == "US Region" else EU_EntityV2


def _ndr_call(config, endpoint, method='GET', query=None, body=None):
    ndr = FortiNDR(config)
    data = json.dumps(build_payload(body)) if body is not None else None
    params = build_payload(query) if query else None
    return ndr.make_rest_call(endpoint, method=method, params=params, data=data)


def mute_detection(config, params):
    detection_uuid = params.get('detection_uuid')
    endpoint = detection_cloud_region(config) + 'detections/{detection_uuid}/mute'.format(detection_uuid=detection_uuid)
    body = {k: params.get(k) for k in ['mute_comment']}
    return _ndr_call(config, endpoint, 'PUT', None, body)

def unmute_detection(config, params):
    detection_uuid = params.get('detection_uuid')
    endpoint = detection_cloud_region(config) + 'detections/{detection_uuid}/unmute'.format(detection_uuid=detection_uuid)
    return _ndr_call(config, endpoint, 'PUT', None, None)

def create_rule(config, params):
    endpoint = detection_cloud_region(config) + 'rules'
    body = {k: params.get(k) for k in ['account_uuid', 'name', 'category', 'query_signature', 'description', 'severity', 'confidence', 'device_ip_fields', 'indicator_fields', 'run_account_uuids', 'auto_resolution_minutes']}
    body.update(params.get('additional_fields') or {})
    return _ndr_call(config, endpoint, 'POST', None, body)

def update_rule(config, params):
    rule_uuid = params.get('rule_uuid')
    endpoint = detection_cloud_region(config) + 'rules/{rule_uuid}'.format(rule_uuid=rule_uuid)
    body = {k: params.get(k) for k in ['account_uuid', 'name', 'category', 'query_signature', 'description', 'severity', 'confidence', 'device_ip_fields', 'indicator_fields', 'run_account_uuids', 'auto_resolution_minutes']}
    body.update(params.get('additional_fields') or {})
    return _ndr_call(config, endpoint, 'PUT', None, body)


def delete_rule(config, params):
    rule_uuid = params.get('rule_uuid')
    endpoint = detection_cloud_region(config) + 'rules/{rule_uuid}'.format(rule_uuid=rule_uuid)
    return _ndr_call(config, endpoint, 'DELETE', None, None)

def enable_rule(config, params):
    rule_uuid = params.get('rule_uuid')
    endpoint = detection_cloud_region(config) + 'rules/{rule_uuid}/enable'.format(rule_uuid=rule_uuid)
    return _ndr_call(config, endpoint, 'PUT', None, None)

def disable_rule(config, params):
    rule_uuid = params.get('rule_uuid')
    endpoint = detection_cloud_region(config) + 'rules/{rule_uuid}/disable'.format(rule_uuid=rule_uuid)
    return _ndr_call(config, endpoint, 'PUT', None, None)

def share_rule(config, params):
    # The documented body is a bare JSON array of account UUIDs.
    ndr = FortiNDR(config)
    rule_uuid = params.get('rule_uuid')
    endpoint = detection_cloud_region(config) + 'rules/{rule_uuid}/share'.format(rule_uuid=rule_uuid)
    return ndr.make_rest_call(endpoint, method='PUT', data=json.dumps(_string_list(params.get('shared_account_uuids'))))


def _string_list(value):
    """Flatten a string (comma-separated), a list or a nested list into non-empty strings (case kept)."""
    out = []
    stack = [value]
    while stack:
        item = stack.pop(0)
        if item is None:
            continue
        if isinstance(item, (list, tuple, set)):
            stack[0:0] = list(item)
        else:
            out.extend(part.strip() for part in str(item).split(',') if part.strip())
    return out


def get_rules_by_uuid(config, params):
    # The bulk endpoint takes a bare JSON array of rule UUIDs as the body.
    ndr = FortiNDR(config)
    endpoint = detection_cloud_region(config) + 'rules/bulk/get/uuid'
    query = build_payload({'rule_account_uuid': params.get('rule_account_uuid')})
    return ndr.make_rest_call(endpoint, method='POST', params=query or None,
                              data=json.dumps(_string_list(params.get('rule_uuids'))))

def mute_rule_for_account(config, params):
    # PUT /v1/rules/{rule}/account/{account}/mute takes no request body (documented).
    rule_uuid = params.get('rule_uuid')
    account_uuid = params.get('account_uuid')
    endpoint = detection_cloud_region(config) + 'rules/{rule_uuid}/account/{account_uuid}/mute'.format(rule_uuid=rule_uuid, account_uuid=account_uuid)
    return _ndr_call(config, endpoint, 'PUT', None, None)


def unmute_rule_for_account(config, params):
    rule_uuid = params.get('rule_uuid')
    account_uuid = params.get('account_uuid')
    endpoint = detection_cloud_region(config) + 'rules/{rule_uuid}/account/{account_uuid}/unmute'.format(rule_uuid=rule_uuid, account_uuid=account_uuid)
    return _ndr_call(config, endpoint, 'PUT', None, None)

def get_rule_muted_devices(config, params):
    rule_uuid = params.get('rule_uuid')
    endpoint = detection_cloud_region(config) + 'rules/{rule_uuid}/muted_devices'.format(rule_uuid=rule_uuid)
    return _ndr_call(config, endpoint, 'GET', None, None)

def create_rule_muted_device(config, params):
    rule_uuid = params.get('rule_uuid')
    endpoint = detection_cloud_region(config) + 'rules/{rule_uuid}/muted_devices'.format(rule_uuid=rule_uuid)
    body = {k: params.get(k) for k in ['account_uuid', 'cidr', 'description']}
    body.update(params.get('additional_fields') or {})
    return _ndr_call(config, endpoint, 'POST', None, body)


def update_rule_muted_device(config, params):
    rule_uuid = params.get('rule_uuid')
    rule_muted_device_uuid = params.get('rule_muted_device_uuid')
    endpoint = detection_cloud_region(config) + 'rules/{rule_uuid}/muted_devices/{rule_muted_device_uuid}'.format(rule_uuid=rule_uuid, rule_muted_device_uuid=rule_muted_device_uuid)
    body = {k: params.get(k) for k in ['account_uuid', 'cidr', 'description'] if params.get(k) is not None}
    body.update(params.get('additional_fields') or {})
    return _ndr_call(config, endpoint, 'PUT', None, body)


def delete_rule_muted_device(config, params):
    rule_uuid = params.get('rule_uuid')
    rule_muted_device_uuid = params.get('rule_muted_device_uuid')
    endpoint = detection_cloud_region(config) + 'rules/{rule_uuid}/muted_devices/{rule_muted_device_uuid}'.format(rule_uuid=rule_uuid, rule_muted_device_uuid=rule_muted_device_uuid)
    return _ndr_call(config, endpoint, 'DELETE', None, None)

def get_active_detection_counts(config, params):
    endpoint = detection_cloud_region(config) + 'rules/active_detection_counts'
    query = {k: params.get(k) for k in ['account_uuid']}
    return _ndr_call(config, endpoint, 'GET', query, None)

def get_detected_resolved_counts(config, params):
    endpoint = detection_cloud_region(config) + 'rules/detected_resolved_counts'
    query = {k: params.get(k) for k in ['account_uuid']}
    return _ndr_call(config, endpoint, 'GET', query, None)

def get_rule_device_counts(config, params):
    rule_uuid = params.get('rule_uuid')
    endpoint = detection_cloud_region(config) + 'rules/{rule_uuid}/device_counts'.format(rule_uuid=rule_uuid)
    return _ndr_call(config, endpoint, 'GET', None, None)

def get_rule_event_counts(config, params):
    rule_uuid = params.get('rule_uuid')
    endpoint = detection_cloud_region(config) + 'rules/{rule_uuid}/event_counts'.format(rule_uuid=rule_uuid)
    return _ndr_call(config, endpoint, 'GET', None, None)

def list_muted_devices(config, params):
    endpoint = detection_cloud_region(config) + 'muted_devices'
    query = {k: params.get(k) for k in ['account_uuid']}
    return _ndr_call(config, endpoint, 'GET', query, None)

def get_muted_device(config, params):
    muted_device_uuid = params.get('muted_device_uuid')
    endpoint = detection_cloud_region(config) + 'muted_devices/{muted_device_uuid}'.format(muted_device_uuid=muted_device_uuid)
    return _ndr_call(config, endpoint, 'GET', None, None)

def create_muted_device(config, params):
    endpoint = detection_cloud_region(config) + 'muted_devices'
    body = {k: params.get(k) for k in ['account_uuid', 'cidr', 'description']}
    body.update(params.get('additional_fields') or {})
    return _ndr_call(config, endpoint, 'POST', None, body)


def update_muted_device(config, params):
    muted_device_uuid = params.get('muted_device_uuid')
    endpoint = detection_cloud_region(config) + 'muted_devices/{muted_device_uuid}'.format(muted_device_uuid=muted_device_uuid)
    body = {k: params.get(k) for k in ['account_uuid', 'cidr', 'description'] if params.get(k) is not None}
    body.update(params.get('additional_fields') or {})
    return _ndr_call(config, endpoint, 'PUT', None, body)


def delete_muted_device(config, params):
    muted_device_uuid = params.get('muted_device_uuid')
    endpoint = detection_cloud_region(config) + 'muted_devices/{muted_device_uuid}'.format(muted_device_uuid=muted_device_uuid)
    return _ndr_call(config, endpoint, 'DELETE', None, None)

def list_excluded_devices(config, params):
    endpoint = detection_cloud_region(config) + 'excluded_devices'
    query = {k: params.get(k) for k in ['account_uuid']}
    return _ndr_call(config, endpoint, 'GET', query, None)

def get_excluded_device(config, params):
    excluded_device_uuid = params.get('excluded_device_uuid')
    endpoint = detection_cloud_region(config) + 'excluded_devices/{excluded_device_uuid}'.format(excluded_device_uuid=excluded_device_uuid)
    return _ndr_call(config, endpoint, 'GET', None, None)

def create_excluded_device(config, params):
    endpoint = detection_cloud_region(config) + 'excluded_devices'
    body = {k: params.get(k) for k in ['account_uuid', 'cidr', 'description']}
    body.update(params.get('additional_fields') or {})
    return _ndr_call(config, endpoint, 'POST', None, body)

def update_excluded_device(config, params):
    excluded_device_uuid = params.get('excluded_device_uuid')
    endpoint = detection_cloud_region(config) + 'excluded_devices/{excluded_device_uuid}'.format(excluded_device_uuid=excluded_device_uuid)
    body = {k: params.get(k) for k in ['account_uuid', 'cidr', 'description'] if params.get(k) is not None}
    body.update(params.get('additional_fields') or {})
    return _ndr_call(config, endpoint, 'PUT', None, body)


def delete_excluded_device(config, params):
    excluded_device_uuid = params.get('excluded_device_uuid')
    endpoint = detection_cloud_region(config) + 'excluded_devices/{excluded_device_uuid}'.format(excluded_device_uuid=excluded_device_uuid)
    return _ndr_call(config, endpoint, 'DELETE', None, None)

def list_subscriptions(config, params):
    endpoint = detection_cloud_region(config) + 'subscriptions'
    query = {k: params.get(k) for k in ['account_uuid']}
    return _ndr_call(config, endpoint, 'GET', query, None)

def create_subscription(config, params):
    endpoint = detection_cloud_region(config) + 'subscriptions'
    account = params.get('account_uuid')
    body = {'name': params.get('name'), 'subscription_types': params.get('subscription_types'),
            'enabled': True if params.get('enabled') is None else bool(params.get('enabled')),
            'account_uuids': [account] if account else []}
    body.update(params.get('additional_fields') or {})
    return _ndr_call(config, endpoint, 'POST', None, body)


def update_subscription(config, params):
    subscription_uuid = params.get('subscription_uuid')
    endpoint = detection_cloud_region(config) + 'subscriptions/{subscription_uuid}'.format(subscription_uuid=subscription_uuid)
    body = {k: params.get(k) for k in ['name', 'subscription_types']}
    body['enabled'] = True if params.get('enabled') is None else bool(params.get('enabled'))
    body.update(params.get('additional_fields') or {})
    return _ndr_call(config, endpoint, 'PUT', None, body)


def delete_subscription(config, params):
    subscription_uuid = params.get('subscription_uuid')
    endpoint = detection_cloud_region(config) + 'subscriptions/{subscription_uuid}'.format(subscription_uuid=subscription_uuid)
    return _ndr_call(config, endpoint, 'DELETE', None, None)

def enable_subscription(config, params):
    subscription_uuid = params.get('subscription_uuid')
    endpoint = detection_cloud_region(config) + 'subscriptions/{subscription_uuid}/enable'.format(subscription_uuid=subscription_uuid)
    return _ndr_call(config, endpoint, 'PUT', None, None)

def disable_subscription(config, params):
    subscription_uuid = params.get('subscription_uuid')
    endpoint = detection_cloud_region(config) + 'subscriptions/{subscription_uuid}/disable'.format(subscription_uuid=subscription_uuid)
    return _ndr_call(config, endpoint, 'PUT', None, None)

def get_ip_blacklist(config, params):
    account_uuid = params.get('account_uuid')
    endpoint = entity_tracking_cloud_region(config) + 'tracking/ip_blacklist/{account_uuid}'.format(account_uuid=account_uuid)
    return _ndr_call(config, endpoint, 'GET', None, None)

def add_ip_blacklist(config, params):
    # Body: {"account_uuid": ..., "ip_blacklist_entries": [{"ip": ..., "description": ...}]}
    endpoint = entity_tracking_cloud_region(config) + 'tracking/ip_blacklist'
    entry = {'ip': params.get('ip'), 'description': params.get('description')}
    body = {'account_uuid': params.get('account_uuid'), 'ip_blacklist_entries': [entry]}
    body.update(params.get('additional_fields') or {})
    return _ndr_call(config, endpoint, 'POST', None, body)


def update_ip_blacklist(config, params):
    # Body: {"ip_blacklist_entry": {"ip": ..., "description": ...}}
    account_uuid = params.get('account_uuid')
    endpoint = entity_tracking_cloud_region(config) + 'tracking/ip_blacklist/{account_uuid}'.format(account_uuid=account_uuid)
    body = {'ip_blacklist_entry': {'ip': params.get('ip'), 'description': params.get('description')}}
    body.update(params.get('additional_fields') or {})
    return _ndr_call(config, endpoint, 'PUT', None, body)


def delete_ip_blacklist(config, params):
    account_uuid = params.get('account_uuid')
    ip = params.get('ip')
    endpoint = entity_tracking_cloud_region(config) + 'tracking/ip_blacklist/{account_uuid}/{ip}'.format(account_uuid=account_uuid, ip=ip)
    return _ndr_call(config, endpoint, 'DELETE', None, None)

def bulk_get_ip_tracking(config, params):
    # Body is {"entities": [{"ip": ...}, ...]}; extra per-entity keys (e.g. event_time) can come via additional_fields.
    endpoint = entity_tracking_cloud_region(config) + 'tracking/bulk/get/ip'
    entity_extra = params.get('additional_fields') or {}
    body = {'entities': [dict({'ip': ip}, **entity_extra) for ip in _string_list(params.get('ip_addresses'))]}
    return _ndr_call(config, endpoint, 'POST', None, body)

def get_annotated_entities(config, params):
    endpoint = entity_v2_cloud_region(config) + 'annotated_entities'
    query = {k: params.get(k) for k in ['account_uuid', 'limit', 'offset']}
    return _ndr_call(config, endpoint, 'GET', query, None)


def get_annotated_values(config, params):
    endpoint = entity_v2_cloud_region(config) + 'annotated_values'
    query = {k: params.get(k) for k in ['account_uuid']}
    return _ndr_call(config, endpoint, 'GET', query, None)

def get_sensor_history(config, params):
    # GET /v1/history accepts sensor_id, sort_order, offset and limit; it rejects account_uuid.
    endpoint = sensor_cloud_region(config) + 'history'
    query = {k: params.get(k) for k in ['sensor_id', 'sort_order', 'offset', 'limit']}
    return _ndr_call(config, endpoint, 'GET', query, None)

def update_sensor(config, params):
    endpoint = sensor_cloud_region(config) + 'sensors/'
    body = {k: params.get(k) for k in ['sensor_id']}
    body.update(params.get('additional_fields') or {})
    return _ndr_call(config, endpoint, 'PUT', None, body)

def add_sensor_tag(config, params):
    sensor_id = params.get('sensor_id')
    tag = params.get('tag')
    endpoint = sensor_cloud_region(config) + 'sensors/{sensor_id}/tags/{tag}'.format(sensor_id=sensor_id, tag=tag)
    return _ndr_call(config, endpoint, 'PUT', None, None)

def delete_sensor_tag(config, params):
    sensor_id = params.get('sensor_id')
    tag = params.get('tag')
    endpoint = sensor_cloud_region(config) + 'sensors/{sensor_id}/tags/{tag}'.format(sensor_id=sensor_id, tag=tag)
    return _ndr_call(config, endpoint, 'DELETE', None, None)

def list_investigations(config, params):
    endpoint = investigation_cloud_region(config) + 'investigations'
    query = {k: params.get(k) for k in ['account_uuid', 'query_account_uuid', 'status', 'limit', 'offset']}
    return _ndr_call(config, endpoint, 'GET', query, None)

def get_investigation(config, params):
    investigation_uuid = params.get('investigation_uuid')
    endpoint = investigation_cloud_region(config) + 'investigations/{investigation_uuid}'.format(investigation_uuid=investigation_uuid)
    return _ndr_call(config, endpoint, 'GET', None, None)

def create_investigation(config, params):
    endpoint = investigation_cloud_region(config) + 'investigations'
    body = {k: params.get(k) for k in ['account_uuid', 'name', 'description', 'query_account_uuids']}
    body.update(params.get('additional_fields') or {})
    return _ndr_call(config, endpoint, 'POST', None, body)

def update_investigation(config, params):
    investigation_uuid = params.get('investigation_uuid')
    endpoint = investigation_cloud_region(config) + 'investigations/{investigation_uuid}'.format(investigation_uuid=investigation_uuid)
    body = {k: params.get(k) for k in ['name', 'description']}
    body.update(params.get('additional_fields') or {})
    return _ndr_call(config, endpoint, 'PUT', None, body)

def delete_investigation(config, params):
    investigation_uuid = params.get('investigation_uuid')
    endpoint = investigation_cloud_region(config) + 'investigations/{investigation_uuid}'.format(investigation_uuid=investigation_uuid)
    return _ndr_call(config, endpoint, 'DELETE', None, None)

def update_investigation_status(config, params):
    investigation_uuid = params.get('investigation_uuid')
    endpoint = investigation_cloud_region(config) + 'investigations/{investigation_uuid}/status'.format(investigation_uuid=investigation_uuid)
    body = {k: params.get(k) for k in ['status']}
    return _ndr_call(config, endpoint, 'PUT', None, body)

def bulk_read_investigations(config, params):
    # Body: {"uuids": [...]} (max 100); include is a query parameter.
    endpoint = investigation_cloud_region(config) + 'investigations/bulk/read'
    query = {k: params.get(k) for k in ['include']}
    body = {'uuids': _string_list(params.get('investigation_uuids'))}
    body.update(params.get('additional_fields') or {})
    return _ndr_call(config, endpoint, 'POST', query, body)


def create_investigation_query(config, params):
    investigation_uuid = params.get('investigation_uuid')
    endpoint = investigation_cloud_region(config) + 'investigations/{investigation_uuid}/queries'.format(investigation_uuid=investigation_uuid)
    body = {k: params.get(k) for k in ['query', 'name', 'limit', 'sort_order', 'start_date', 'end_date']}
    body.update(params.get('additional_fields') or {})
    return _ndr_call(config, endpoint, 'POST', None, body)

def delete_investigation_query(config, params):
    investigation_uuid = params.get('investigation_uuid')
    query_uuid = params.get('query_uuid')
    endpoint = investigation_cloud_region(config) + 'investigations/{investigation_uuid}/queries/{query_uuid}'.format(investigation_uuid=investigation_uuid, query_uuid=query_uuid)
    return _ndr_call(config, endpoint, 'DELETE', None, None)

def add_investigation_note(config, params):
    # The documented field is "description" (the note text).
    investigation_uuid = params.get('investigation_uuid')
    endpoint = investigation_cloud_region(config) + 'investigations/{investigation_uuid}/notes'.format(investigation_uuid=investigation_uuid)
    body = {'description': params.get('note')}
    body.update(params.get('additional_fields') or {})
    return _ndr_call(config, endpoint, 'POST', None, body)


def delete_investigation_note(config, params):
    investigation_uuid = params.get('investigation_uuid')
    note_uuid = params.get('note_uuid')
    endpoint = investigation_cloud_region(config) + 'investigations/{investigation_uuid}/notes/{note_uuid}'.format(investigation_uuid=investigation_uuid, note_uuid=note_uuid)
    return _ndr_call(config, endpoint, 'DELETE', None, None)

def list_playbooks(config, params):
    # GET /v1/playbooks takes search/sort_by/sort_order/offset/limit (no account_uuid).
    endpoint = investigation_cloud_region(config) + 'playbooks'
    query = {k: params.get(k) for k in ['search', 'sort_by', 'sort_order', 'offset', 'limit']}
    return _ndr_call(config, endpoint, 'GET', query, None)

def get_playbook(config, params):
    playbook_uuid = params.get('playbook_uuid')
    endpoint = investigation_cloud_region(config) + 'playbooks/{playbook_uuid}'.format(playbook_uuid=playbook_uuid)
    return _ndr_call(config, endpoint, 'GET', None, None)

def add_investigation_playbook(config, params):
    investigation_uuid = params.get('investigation_uuid')
    endpoint = investigation_cloud_region(config) + 'investigations/{investigation_uuid}/playbooks'.format(investigation_uuid=investigation_uuid)
    body = {k: params.get(k) for k in ['playbook_uuid']}
    body.update(params.get('additional_fields') or {})
    return _ndr_call(config, endpoint, 'POST', None, body)

def delete_investigation_playbook(config, params):
    investigation_uuid = params.get('investigation_uuid')
    playbook_uuid = params.get('playbook_uuid')
    endpoint = investigation_cloud_region(config) + 'investigations/{investigation_uuid}/playbooks/{playbook_uuid}'.format(investigation_uuid=investigation_uuid, playbook_uuid=playbook_uuid)
    return _ndr_call(config, endpoint, 'DELETE', None, None)

operations = {
    'get_detection_events': get_detection_events,
    'get_detection_rule_indicators': get_detection_rule_indicators,
    'get_pcap_tasks': get_pcap_tasks,
    'download_pcap_task_file': download_pcap_task_file,
    'terminate_pcap_task': terminate_pcap_task,
    'delete_pcap_task': delete_pcap_task,
    'get_sensors': get_sensors,
    'get_devices_with_detection': get_devices_with_detection,
    'get_telemetry_events': get_telemetry_events,
    'get_telemetry_bandwidth': get_telemetry_bandwidth,
    'get_telemetry_packetstats': get_telemetry_packetstats,
    'get_entity_tracking': get_entity_tracking,
    'get_entity_summary': get_entity_summary,
    'get_entity_pdns': get_entity_pdns,
    'get_detections': get_detections,
    'get_detection_alerts': get_detection_alerts,
    'find_ai_service_hits': find_ai_service_hits,
    'resolve_detection': resolve_detection,
    'get_detection_rules': get_detection_rules,
    'get_detection_rule_details': get_detection_rule_details,
    'get_detection_rule_events': get_detection_rule_events,
    'add_annotation': add_annotation,
    'retrieve_annotations': retrieve_annotations,
    'modify_annotation': modify_annotation,
    'delete_annotation': delete_annotation,
    'retrieve_annotation_for_entities': retrieve_annotation_for_entities,
    'add_or_replace_entities_to_annotation': add_or_replace_entities_to_annotation,
    'execute_an_api_call': execute_an_api_call,
    'mute_detection': mute_detection,
    'unmute_detection': unmute_detection,
    'create_rule': create_rule,
    'update_rule': update_rule,
    'delete_rule': delete_rule,
    'enable_rule': enable_rule,
    'disable_rule': disable_rule,
    'share_rule': share_rule,
    'get_rules_by_uuid': get_rules_by_uuid,
    'mute_rule_for_account': mute_rule_for_account,
    'unmute_rule_for_account': unmute_rule_for_account,
    'get_rule_muted_devices': get_rule_muted_devices,
    'create_rule_muted_device': create_rule_muted_device,
    'update_rule_muted_device': update_rule_muted_device,
    'delete_rule_muted_device': delete_rule_muted_device,
    'get_active_detection_counts': get_active_detection_counts,
    'get_detected_resolved_counts': get_detected_resolved_counts,
    'get_rule_device_counts': get_rule_device_counts,
    'get_rule_event_counts': get_rule_event_counts,
    'list_muted_devices': list_muted_devices,
    'get_muted_device': get_muted_device,
    'create_muted_device': create_muted_device,
    'update_muted_device': update_muted_device,
    'delete_muted_device': delete_muted_device,
    'list_excluded_devices': list_excluded_devices,
    'get_excluded_device': get_excluded_device,
    'create_excluded_device': create_excluded_device,
    'update_excluded_device': update_excluded_device,
    'delete_excluded_device': delete_excluded_device,
    'list_subscriptions': list_subscriptions,
    'create_subscription': create_subscription,
    'update_subscription': update_subscription,
    'delete_subscription': delete_subscription,
    'enable_subscription': enable_subscription,
    'disable_subscription': disable_subscription,
    'get_ip_blacklist': get_ip_blacklist,
    'add_ip_blacklist': add_ip_blacklist,
    'update_ip_blacklist': update_ip_blacklist,
    'delete_ip_blacklist': delete_ip_blacklist,
    'bulk_get_ip_tracking': bulk_get_ip_tracking,
    'get_annotated_entities': get_annotated_entities,
    'get_annotated_values': get_annotated_values,
    'get_sensor_history': get_sensor_history,
    'update_sensor': update_sensor,
    'add_sensor_tag': add_sensor_tag,
    'delete_sensor_tag': delete_sensor_tag,
    'list_investigations': list_investigations,
    'get_investigation': get_investigation,
    'create_investigation': create_investigation,
    'update_investigation': update_investigation,
    'delete_investigation': delete_investigation,
    'update_investigation_status': update_investigation_status,
    'bulk_read_investigations': bulk_read_investigations,
    'create_investigation_query': create_investigation_query,
    'delete_investigation_query': delete_investigation_query,
    'add_investigation_note': add_investigation_note,
    'delete_investigation_note': delete_investigation_note,
    'list_playbooks': list_playbooks,
    'get_playbook': get_playbook,
    'add_investigation_playbook': add_investigation_playbook,
    'delete_investigation_playbook': delete_investigation_playbook,
}


# ---- Dropdown (picker) sources ---------------------------------------------
# A picker returns "label [uuid]" strings. The bare id is parsed back out of
# every *_uuid / sensor_id parameter before the operation runs (see
# _with_bare_ids), so a picked value and a typed UUID behave the same.
_PICKER_LIMIT = 100


def _picker_labels(items, id_key, label_key, limit=_PICKER_LIMIT):
    labels = []
    for item in (items or [])[:limit]:
        if not isinstance(item, dict) or not item.get(id_key):
            continue
        labels.append('{0} [{1}]'.format(item.get(label_key) or item[id_key], item[id_key]))
    return labels


def _picker(list_fn, list_field, id_key, label_key):
    def picker(config, params):
        resp = list_fn(config, {}) or {}
        items = resp.get(list_field, []) if isinstance(resp, dict) else []
        return _picker_labels(items, id_key, label_key)
    return picker


list_rule_options = _picker(get_detection_rules, 'rules', 'uuid', 'name')
list_sensor_options = _picker(get_sensors, 'sensors', 'sensor_id', 'hostname')
list_investigation_options = _picker(list_investigations, 'investigations', 'uuid', 'name')
list_playbook_options = _picker(list_playbooks, 'playbooks', 'uuid', 'name')
list_subscription_options = _picker(list_subscriptions, 'subscriptions', 'uuid', 'name')
list_muted_device_options = _picker(list_muted_devices, 'muted_devices', 'uuid', 'cidr')

operations.update({
    'list_rule_options': list_rule_options,
    'list_sensor_options': list_sensor_options,
    'list_investigation_options': list_investigation_options,
    'list_playbook_options': list_playbook_options,
    'list_subscription_options': list_subscription_options,
    'list_muted_device_options': list_muted_device_options,
})


def _bare_id(value):
    """'Label [id]' (a picker value) -> 'id'; anything else unchanged."""
    if isinstance(value, str) and value.endswith(']') and ' [' in value:
        return value[value.rindex(' [') + 2:-1]
    return value


def _with_bare_ids(fn):
    def wrapped(config, params):
        for key in list(params.keys()):
            if key == 'sensor_id' or key.endswith('_uuid'):
                params[key] = _bare_id(params[key])
        return fn(config, params)
    wrapped.__name__ = getattr(fn, '__name__', 'op')
    return wrapped


operations = {name: _with_bare_ids(fn) for name, fn in operations.items()}
