import json
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

from bench.pages import create_bench_server
from issue.pages import create_teacher_server


SHOW = 'Q01'
SAMPLES = Path(__file__).resolve().parents[1] / 'samples'


class Forms(HTMLParser):
    def __init__(self, markup):
        super().__init__(convert_charrefs=True)
        self.found = []
        self.active = None
        self.feed(markup)
        self.close()

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if tag == 'form':
            self.active = {'action': attrs.get('action'), 'method': attrs.get('method'),
                           'enctype': attrs.get('enctype'), 'hidden': {}, 'files': []}
            self.found.append(self.active)
        if tag == 'input' and self.active is not None:
            if attrs.get('type') == 'hidden':
                self.active['hidden'][attrs['name']] = attrs.get('value', '')
            if attrs.get('type') == 'file':
                self.active['files'].append(attrs['name'])

    def handle_endtag(self, tag):
        if tag == 'form':
            self.active = None


@dataclass(frozen=True)
class Response:
    status: int
    body: bytes
    headers: dict

    @property
    def text(self):
        return self.body.decode('utf-8')

    def json(self):
        return json.loads(self.body)

    def find_form(self, action):
        matching = [item for item in Forms(self.text).found if item['action'] == action]
        if len(matching) != 1:
            raise AssertionError(f'expected one {action} form, got {len(matching)}')
        return matching[0]


class Client:
    def __init__(self, port):
        self.base = f'http://127.0.0.1:{port}'
        self.opener = build_opener(ProxyHandler({}))

    def _request(self, path, *, body=None, content_type=None, browser=False):
        headers = {'Accept': 'text/html' if browser else 'application/json'}
        if content_type:
            headers['Content-Type'] = content_type
        request = Request(self.base + path, data=body, headers=headers)
        try:
            response = self.opener.open(request, timeout=10)
        except HTTPError as error:
            response = error
        with response:
            return Response(response.code, response.read(), dict(response.headers.items()))

    def get(self, path, *, browser=False, **query):
        return self._request(f'{path}?{urlencode(query)}' if query else path, browser=browser)

    def post(self, path, fields, *, browser=False):
        return self._request(path, body=urlencode(fields).encode('ascii'),
                             content_type='application/x-www-form-urlencoded', browser=browser)

    def upload(self, path, field, file, *, fields=None, browser=False):
        boundary = 'quilt-workday-form-881'
        start = f'--{boundary}\r\n'.encode('ascii')
        pieces = []
        for name, value in (fields or {}).items():
            pieces.append(start + f'Content-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode('utf-8'))
        file_header = (f'Content-Disposition: form-data; name="{field}"; filename="original.json"\r\n'
                       'Content-Type: application/json\r\n\r\n').encode('ascii')
        pieces.extend((start + file_header + file + b'\r\n', f'--{boundary}--\r\n'.encode('ascii')))
        return self._request(path, body=b''.join(pieces),
                             content_type=f'multipart/form-data; boundary={boundary}', browser=browser)


class Station:
    def __init__(self, server):
        self.server = server
        self.client = Client(server.server_port)
        self.thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.025}, daemon=True)
        self.thread.start()

    def stop(self):
        if self.thread.is_alive():
            self.server.shutdown()
            self.server.server_close()
            self.thread.join(timeout=5)
        if self.thread.is_alive():
            raise AssertionError('loopback service did not stop')


class WorkdayCase(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory(prefix='quilt-workday-')
        self.addCleanup(workspace.cleanup)
        self.teacher_db = Path(workspace.name) / 'teacher.sqlite'
        self.bench_db = Path(workspace.name) / 'bench.sqlite'
        self.start_teacher(seed=True)
        self.start_bench()

    def start_teacher(self, *, seed=False):
        self.teacher_station = Station(create_teacher_server(self.teacher_db, seed=seed))
        self.addCleanup(self.teacher_station.stop)
        self.teacher = self.teacher_station.client

    def start_bench(self):
        self.bench_station = Station(create_bench_server(self.bench_db))
        self.addCleanup(self.bench_station.stop)
        self.bench = self.bench_station.client

    def restart_teacher(self, *, seed=False):
        self.teacher_station.stop()
        self.start_teacher(seed=seed)

    def restart_bench(self):
        self.bench_station.stop()
        self.start_bench()

    def expect(self, response, status=200):
        self.assertEqual(response.status, status, response.text)
        return response

    def add_piece(self, piece_id, *, show=SHOW, front='织布正面', back='织布反面', pattern='#.\n.#'):
        fields = {'show': show, 'piece_id': piece_id, 'front': front, 'back': back, 'pattern': pattern}
        return self.expect(self.teacher.post('/pieces', fields), 201).json()

    def observe(self, number, left, right, face, *, show=SHOW, status=201):
        fields = {'show': show, 'number': number, 'left': left if '/' in left else f'{show}/{left}',
                  'right': right if '/' in right else f'{show}/{right}', 'face': face}
        return self.expect(self.teacher.post('/measure', fields), status).json()

    def preview(self, left, right, *, browser=False, show=SHOW, revision=None, status=200):
        fields = {'show': show, 'left': f'{show}/{left}', 'right': f'{show}/{right}'}
        if revision is not None:
            fields['revision'] = revision
        return self.expect(self.teacher.get('/preview', browser=browser, **fields), status)

    def issue(self, left, right, *, show=SHOW):
        confirmation = self.preview(left, right, browser=True, show=show).find_form('/issue')
        self.assertEqual(confirmation['method'], 'post')
        ticket = self.expect(self.teacher.post(confirmation['action'], confirmation['hidden']), 201).json()
        return ticket

    def ticket_file(self, ticket):
        result = self.expect(self.teacher.get('/ticket', ticket_id=ticket['ticket_id']))
        self.assertIn('attachment', result.headers['Content-Disposition'])
        self.assertEqual(result.json(), ticket)
        return result.body

    def load(self, ticket):
        upload = self.expect(self.bench.get('/', browser=True)).find_form('/load')
        return self.expect(self.bench.upload(upload['action'], upload['files'][0], self.ticket_file(ticket))).json()

    def stitch(self, ticket, operation, face=None, *, status=200, browser=False):
        fields = {'ticket_id': ticket['ticket_id'], 'operation': operation, 'face': face or ticket['face']}
        return self.expect(self.bench.post('/stitch', fields, browser=browser), status)

    def receipt_file(self, ticket):
        response = self.expect(self.bench.get('/receipt', ticket_id=ticket['ticket_id']))
        self.assertIn('attachment', response.headers['Content-Disposition'])
        return response.body

    def sewn_file(self, left, right, operation):
        ticket = self.issue(left, right)
        self.load(ticket)
        self.stitch(ticket, operation)
        return ticket, self.receipt_file(ticket)

    def receive(self, raw, *, show=SHOW, status=200, browser=False):
        upload = self.expect(self.teacher.get('/exhibit', show=show, browser=True)).find_form('/receive')
        self.assertEqual(upload['enctype'], 'multipart/form-data')
        return self.expect(self.teacher.upload(upload['action'], upload['files'][0], raw,
                                               fields=upload['hidden'], browser=browser), status)

    def exhibit(self, show=SHOW):
        return self.expect(self.teacher.get('/exhibit', show=show)).json()

    def release(self, *, show=SHOW, status=201, browser=False):
        fields = {'show': show, 'confirm': '1'}
        return self.expect(self.teacher.post('/release', fields, browser=browser), status)

    def tickets(self, show=SHOW):
        return self.expect(self.teacher.get('/tickets', show=show)).json()['tickets']

    def teacher_counts(self):
        with closing(sqlite3.connect(self.teacher_db)) as conn:
            return {table: conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
                    for table in ('piece_revisions', 'measure_revisions', 'observations', 'show_requirements',
                                  'issuances', 'received_receipts', 'show_items', 'initialized_workdays')}

    def bench_count(self):
        with closing(sqlite3.connect(self.bench_db)) as conn:
            return conn.execute('SELECT COUNT(*) FROM stitch_results').fetchone()[0]
