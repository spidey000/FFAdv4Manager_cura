from datetime import datetime, timedelta, timezone
import json

import pytest

from server.observability import query_events


SCHEDULED = 'printer.schedule.started'
MANUAL = 'printer.print.start_acknowledged'


def test_event_types_cover_period_before_filters_and_pagination(tmp_path):
    logs = tmp_path / 'logs'
    logs.mkdir()
    now = datetime.now(timezone.utc)

    def entry(name, hours=0, **fields):
        stamp = now - timedelta(hours=hours, minutes=1)
        return json.dumps({'timestamp': stamp.isoformat(), 'event': name, **fields}) + '\n'

    (logs / 'operations.jsonl.1').write_text(entry('expired', 25) + entry(MANUAL, 2))
    others = [f'other.{i}' for i in range(21)]
    (logs / 'operations.jsonl').write_text(
        entry(SCHEDULED) + ''.join(entry(name) for name in others)
        + entry('slice.failed', trace_id='job', error='engine') * 2)
    results = query_events(tmp_path, {'hours': ['24'], 'level': ['error'], 'trace_id': ['job'],
                                     'q': ['ENGINE'], 'limit': ['1'], 'offset': ['1']})
    assert results['total'] == 2
    assert [row['event'] for row in results['events']] == ['slice.failed']
    assert results['event_types'] == sorted([MANUAL, SCHEDULED, 'slice.failed', *others])
    recent = query_events(tmp_path, {'hours': ['1'], 'event_type': [MANUAL]})
    assert recent['events'] == []
    assert recent['event_types'] == sorted([SCHEDULED, 'slice.failed', *others])


def test_selected_types_match_exactly_and_combine_with_other_filters(tmp_path):
    logs = tmp_path / 'logs'
    logs.mkdir()
    stamp = datetime.now(timezone.utc).isoformat()
    rows = [dict(timestamp=stamp, trace_id='job', event=name, file='part.gx')
            for name in [MANUAL, SCHEDULED, SCHEDULED + '.extra', 'slice.completed']]
    rows.extend([{**rows[0], 'status': 500}, {**rows[0], 'trace_id': 'other'},
                 {**rows[1], 'file': 'other.gx'}])
    (logs / 'operations.jsonl').write_text('\n'.join(map(json.dumps, rows)))
    query = {'event_type': [MANUAL, SCHEDULED], 'level': ['info'], 'trace_id': ['job'], 'q': ['part.gx']}
    result = query_events(tmp_path, query)
    assert [row['event'] for row in result['events']] == [SCHEDULED, MANUAL]
    legacy = query_events(tmp_path, {'event': ['SCHEDULE'], 'q': ['part.gx']})
    assert [row['event'] for row in legacy['events']] == [SCHEDULED + '.extra', SCHEDULED]
    with pytest.raises(ValueError, match='Filter is too long'):
        query_events(tmp_path, {'event_type': [MANUAL, 'x' * 121]})


def test_category_is_independent_of_severity_and_distinguishes_shared_commands(tmp_path):
    logs = tmp_path / 'logs'
    logs.mkdir()
    stamp = datetime.now(timezone.utc).isoformat()
    rows = [{'event': 'printer.command.completed', 'command': [cmd], 'return_code': code}
            for cmd, code in [('position', 0), ('files', 0), ('print', 1), ('camera', 0)]]
    rows.extend([{'event': SCHEDULED}, {'event': 'slice.started'}, {'event': 'http.request.started'},
                 {'event': 'printer.transaction.completed', 'operation': 'actions', 'action': 'pause'},
                 {'event': 'printer.command.completed', 'command': ['profiles', 'list']}])
    (logs / 'operations.jsonl').write_text('\n'.join(json.dumps(dict(row, timestamp=stamp)) for row in rows))
    result = query_events(tmp_path, {'category': ['printing'], 'level': ['error']})
    assert [row['command'] for row in result['events']] == [['print']]
    assert result['event_types'] == sorted([SCHEDULED, 'printer.command.completed', 'printer.transaction.completed'])
    assert [row['category'] for row in query_events(tmp_path, {})['events']] == [
        'system', 'printing', 'http', 'slicing', 'printing', 'camera', 'printing', 'files', 'status']
    with pytest.raises(ValueError, match='category'):
        query_events(tmp_path, {'category': ['info']})
