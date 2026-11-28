import json
from concurrent.futures import ThreadPoolExecutor
from urllib.error import URLError

from tests.http_fixture import WorkdayCase


class BenchTests(WorkdayCase):
    def test_offline_stitch(self):
        ticket = self.issue('A', 'C')
        self.load(ticket)
        held_client = self.teacher
        self.teacher_station.stop()
        with self.assertRaises(URLError):
            held_client.get('/')
        self.restart_bench()
        page = self.expect(self.bench.get('/ticket', ticket_id=ticket['ticket_id'], browser=True))
        for label in ('靛布细点', '浅灰疏线', '赭布斜纹', '米布平纹', '反向'):
            self.assertIn(label, page.text)
        stitch = page.find_form('/stitch')
        self.assertEqual(stitch['hidden'], {'ticket_id': ticket['ticket_id']})
        result = self.expect(self.bench.post(stitch['action'], {**stitch['hidden'], 'operation': 'S-AC', 'face': 'reversed'},
                                             browser=True))
        self.assertIn('已实缝', result.text)
        receipt = json.loads(self.receipt_file(ticket))
        self.assertEqual((receipt['ticket_id'], receipt['issuance'], receipt['operation'], receipt['face']),
                         (ticket['ticket_id'], ticket['issuance'], 'S-AC', 'reversed'))
        self.assertEqual((receipt['left'], receipt['right']), ('A', 'C'))
        self.assertEqual((receipt['left_revision'], receipt['right_revision']),
                         (ticket['left']['revision'], ticket['right']['revision']))
        self.assertEqual(self.bench_count(), 1)

    def test_wrong_face(self):
        ticket = self.issue('A', 'C')
        self.load(ticket)
        self.stitch(ticket, 'S-AC', 'same', status=409)
        self.expect(self.bench.get('/receipt', ticket_id=ticket['ticket_id']), 404)
        self.assertEqual(self.bench_count(), 0)
        response = self.stitch(ticket, 'S-AC').json()
        self.assertEqual(response['receipt']['face'], 'reversed')
        self.assertEqual(self.bench_count(), 1)

    def test_package_load(self):
        ticket = self.issue('A', 'C')
        good = self.ticket_file(ticket)
        damaged = json.loads(good)
        damaged['evidence'].pop(0)
        self.expect(self.bench.upload('/load', 'package', json.dumps(damaged).encode()), 400)
        self.expect(self.bench.upload('/load', 'package', b'bad-json'), 400)
        self.assertEqual(self.expect(self.bench.get('/')).json()['loaded'], [])
        self.load(ticket)
        self.stitch(ticket, 'S-AC')
        original = self.receipt_file(ticket)
        self.restart_bench()
        replay = self.expect(self.bench.upload('/load', 'package', good)).json()
        self.assertEqual(replay['ticket'], ticket)
        self.assertEqual(replay['receipt'], json.loads(original))
        changed = json.loads(good)
        changed['left']['front'] = '另一份来件'
        self.expect(self.bench.upload('/load', 'package', json.dumps(changed).encode()), 409)
        self.assertEqual(self.expect(self.bench.get('/ticket', ticket_id=ticket['ticket_id'])).json(), replay)
        self.assertEqual(self.receipt_file(ticket), original)
        self.assertEqual(self.bench_count(), 1)

    def test_exact_replay(self):
        ticket = self.issue('A', 'C')
        self.load(ticket)
        first = self.stitch(ticket, 'S-AC').json()['receipt']
        original = self.receipt_file(ticket)
        self.restart_bench()
        self.assertEqual(self.stitch(ticket, 'S-AC').json()['receipt'], first)
        self.stitch(ticket, 'S-OTHER', status=409)
        self.stitch(ticket, 'S-AC', 'same', status=409)
        self.assertEqual(self.receipt_file(ticket), original)
        self.assertEqual(self.bench_count(), 1)

    def test_unknown_ticket(self):
        fields = {'ticket_id': 'UNLOADED', 'operation': 'S-AC', 'face': 'reversed'}
        self.expect(self.bench.post('/stitch', fields), 404)
        self.expect(self.bench.get('/receipt', ticket_id='UNLOADED'), 404)
        self.assertEqual(self.bench_count(), 0)

    def test_concurrent_first_stitch(self):
        ticket = self.issue('A', 'C')
        self.load(ticket)

        def post(operation):
            return self.bench.post('/stitch', {'ticket_id': ticket['ticket_id'], 'operation': operation,
                                               'face': 'reversed'})

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(post, ['S-FIRST', 'S-SECOND']))
        self.assertEqual(sorted(result.status for result in results), [200, 409])
        winner = next(result.json()['receipt'] for result in results if result.status == 200)
        self.assertEqual(json.loads(self.receipt_file(ticket)), winner)
        self.assertEqual(self.bench_count(), 1)
