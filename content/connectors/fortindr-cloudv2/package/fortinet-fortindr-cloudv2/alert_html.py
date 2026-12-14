"""HTML rendering of a FortiNDR Cloud detection for the FortiSOAR alert description.

Rules: every style is inline, there is no <style>/<script>/<link>/<img>, nothing is imported by the
markup, and every value is escaped. Colours are translucent or inherited so the card reads on both
the dark and the light FortiSOAR theme.
"""
import re
from html import escape

SEV_COLORS = {
    'critical': '#d9363e',
    'high': '#f0762a',
    'medium': '#e3a008',
    'low': '#2f9e6f',
}
MUTED = 'opacity:.7'
BORDER = '1px solid rgba(128,140,160,.35)'
CELL_LABEL = 'border:0;padding:5px 14px 5px 0;white-space:nowrap;vertical-align:top;' + MUTED
CELL_VALUE = 'border:0;padding:5px 16px 5px 0;vertical-align:top;word-break:break-word'
MONO = 'font-family:SFMono-Regular,Menlo,Consolas,monospace;font-size:12px'
RULE_DESCRIPTION_LIMIT = 3200
# FortiSOC clips a description at about 400 characters of VISIBLE text (tags do not count) behind a
# "View More" link. Everything an analyst needs to triage sits before that point; the rule explanation
# comes next, so the clip lands inside prose, where a cut reads naturally.
SUMMARY_TEXT_BUDGET = 400


def _e(value):
    return escape('' if value is None else str(value), quote=True)


def _pill(text, color='', solid=False):
    if solid:
        style = 'background:{0};color:#fff;border:1px solid {0}'.format(color)
    else:
        style = 'background:rgba(128,140,160,.16);border:{0}'.format(BORDER)
    return ('<span style="display:inline-block;padding:2px 10px;margin:0 6px 4px 0;border-radius:999px;'
            'font-size:12px;font-weight:600;{0}">{1}</span>'.format(style, _e(text)))


def _row(label, value_html):
    return '<tr><td style="{0}">{1}</td><td style="{2}">{3}</td></tr>'.format(
        CELL_LABEL, _e(label), CELL_VALUE, value_html)


def _trim(text, limit):
    """Cut at a sentence or word boundary, never mid-word, and say so."""
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind('. '), cut.rfind('.\n'))
    cut = cut[:end + 1] if end > limit * 0.5 else cut[:cut.rfind(' ')]
    return cut.rstrip() + ' \u2026'


def _rule_parts(text):
    """Split the rule text (markdown) into (explanation html, steps title, steps html).

    A '## Next Steps 1. a 2. b' run becomes a title and an ordered list; the rest are paragraphs.
    """
    about, title, steps_html = [], '', ''
    for part in [p.strip() for p in text.replace('\r\n', '\n').split('\n\n') if p.strip()]:
        head = re.match(r'^#{1,6}\s*([^0-9\n]+?)\s*(?=\d+\.\s|$)(.*)$', part, re.S)
        if head:
            steps = [x.strip() for x in re.split(r'(?:^|\s)\d+\.\s+', head.group(2)) if x.strip()]
            title = head.group(1)
            steps_html = '<ol style="margin:0;padding-left:22px;line-height:1.5">{0}</ol>'.format(
                ''.join('<li style="margin:0 0 4px 0">{0}</li>'.format(_e(x)) for x in steps))
            continue
        about.append('<p style="margin:0 0 8px 0;line-height:1.5">{0}</p>'.format(_e(part)))
    return ''.join(about), title, steps_html


def _section(title, body):
    return ('<div style="margin:0 0 6px 0;font-size:11px;font-weight:700;letter-spacing:.08em;'
            'text-transform:uppercase;{0}">{1}</div>{2}'.format(MUTED, _e(title), body))


def _col(grow, basis, inner):
    """One column of a wrapping row. grow=0 sizes it to its content; grow>0 fills the width. Wraps when narrow."""
    size = 'auto' if not grow else '{0}px'.format(basis)
    return '<div style="flex:{0} 1 {1};min-width:0">{2}</div>'.format(grow, size, inner)


def _row_of(*cols):
    return '<div style="display:flex;flex-wrap:wrap;gap:8px 48px;margin-top:14px">{0}</div>'.format(''.join(cols))


def _ts(iso):
    """2026-12-14T09:14:56.269594Z -> 2026-12-14 09:14:56 (UTC); anything else is shown as given."""
    m = re.match(r'^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2}:\d{2})', str(iso or ''))
    return '{0} {1}'.format(m.group(1), m.group(2)) if m else str(iso or 'unknown')


def render_alert_html(item, portal_url=''):
    """item: the enriched detection dict get_detection_alerts returns for one alert."""
    sev = str(item.get('severity') or 'Medium')
    sev_color = SEV_COLORS.get(sev.lower(), SEV_COLORS['medium'])
    rule_name = item.get('rule_name') or 'FortiNDR Cloud detection'

    mitre = item.get('mitre_attack_ids') or []
    pills = ''.join([
        _pill(sev, sev_color, solid=True),
        _pill(item['rule_category']) if item.get('rule_category') else '',
        _pill(item['rule_confidence'] + ' confidence') if item.get('rule_confidence') else '',
        _pill(item['status'].capitalize()) if item.get('status') else ''])
    pills += ''.join(
        '<a href="https://attack.mitre.org/techniques/{0}/" target="_blank" style="text-decoration:none;'
        'color:inherit">{1}</a>'.format(_e(m.replace('.', '/')), _pill(m)) for m in mitre)
    link = ''
    if item.get('detection_url') or portal_url:
        link = ('<a href="{0}" target="_blank" style="font-size:13px;font-weight:600;white-space:nowrap">'
                'Open in FortiNDR Cloud \u2197</a>'.format(_e(item.get('detection_url') or portal_url)))
    top = ('<div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:baseline;gap:6px 24px">'
           '<div style="font-size:16px;font-weight:700">{0}</div>{1}</div>'
           '<div style="margin-top:8px">{2}</div>').format(_e(rule_name), link, pills)

    # Detection: compact, and rows with nothing to say are left out rather than shown as dashes.
    device = item.get('device_ip') or ''
    host = item.get('hostname') or ''
    who = '<span style="{0}">{1}</span>'.format(MONO, _e(device)) if device else ''
    if host:
        who += (' ' if who else '') + _e(host)
    first, last = _ts(item.get('first_seen')), _ts(item.get('last_seen'))
    seen = first if first == last else '{0} to {1}'.format(first, last)
    rows = [('Device', who)] if who else []
    if item.get('username'):
        rows.append(('User', _e(item['username'])))
    if item.get('sensor_id'):
        rows.append(('Sensor', _e(item['sensor_id'])))
    rows.append(('Events', _e(item.get('event_count', 0))))
    rows.append(('Seen (UTC)', _e(seen)))
    detection = _section('Detection', '<table style="border:0;border-collapse:collapse;font-size:13px;width:auto">'
                                      '{0}</table>'.format(''.join(_row(k, v) for k, v in rows)))

    indicators = item.get('indicators') or []
    ind_html = ''
    if indicators:
        irows = ''.join(
            '<tr><td style="padding:5px 12px 5px 8px;border:0;border-top:{0};white-space:nowrap;width:1%;{1}">{2}</td>'
            '<td style="padding:5px 8px;border:0;border-top:{0};{3};word-break:break-all">{4}</td></tr>'.format(
                BORDER, MUTED, _e(i.get('type')), MONO, _e(i.get('value'))) for i in indicators[:25])
        more = ('<div style="padding:6px 8px;{0}">+{1} more in FortiNDR Cloud</div>'.format(
            MUTED, len(indicators) - 25) if len(indicators) > 25 else '')
        ind_html = _section('Indicators ({0})'.format(len(indicators)),
                            '<table style="border-collapse:collapse;width:auto;font-size:13px;border:{0}">'
                            '{1}</table>{2}'.format(BORDER, irows, more))

    # Row 1 is everything needed to triage and sizes to its content. Row 2 is the rule explanation
    # (prose first, so the View More clip lands inside it) with the Next Steps list beside it.
    body = _row_of(*([_col(0, 0, detection)] + ([_col(0, 0, ind_html)] if ind_html else [])))
    rule_desc = (item.get('rule_description') or '').strip()
    about, steps_title, steps = _rule_parts(_trim(rule_desc, RULE_DESCRIPTION_LIMIT)) if rule_desc else ('', '', '')
    cols = []
    if about:
        cols.append(_col(3, 420, _section('About this rule', '<div style="font-size:13px">{0}</div>'.format(about))))
    if steps:
        cols.append(_col(2, 300, _section(steps_title or 'Next steps',
                                          '<div style="font-size:13px">{0}</div>'.format(steps))))
    if cols:
        body += _row_of(*cols)

    return ('<div style="font-family:inherit;font-size:14px;line-height:1.4;border-left:4px solid {0};'
            'padding:4px 0 4px 14px;width:auto">{1}{2}</div>').format(sev_color, top, body)


def visible_text(html_text):
    """The text a reader sees: tags removed, entities decoded, whitespace collapsed (what the clip counts)."""
    from html import unescape
    return re.sub(r'\s+', ' ', unescape(re.sub(r'<[^>]+>', ' ', html_text))).strip()
