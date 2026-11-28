import copy
import json

from tests.http_fixture import SHOW, WorkdayCase


class ExhibitTests(WorkdayCase):
    def test_receipt_replay(self):
        _, raw = self.sewn_file('A', 'C', 'S-AC')
        first = self.receive(raw).json()
        repeated = self.receive(raw).json()
        self.assertEqual(first, repeated)
        self.assertEqual(first['received']['receipt'], json.loads(raw))
        self.assertEqual(len(first['receipts']), 1)
        self.assertEqual(first['coverage']['missing'], [['C', 'D']])

    def test_receipt_binding(self):
        _, first_raw = self.sewn_file('A', 'C', 'S-AC')
        _, last_raw = self.sewn_file('C', 'D', 'S-CD')
        first = json.loads(first_raw)
        last = json.loads(last_raw)
        self.receive(first_raw)
        baseline = self.exhibit()
        cases = [
            (last, {'show': 'Q02'}), (last, {'ticket_id': 'UNKNOWN'}),
            (last, {'issuance': first['issuance']}), (last, {'left': 'B'}),
            (last, {'left_revision': first['left_revision']}), (last, {'face': 'same'}),
            (last, {'receipt_id': first['receipt_id']}), (first, {'operation': 'DIFFERENT'}),
            (first, {'receipt_id': 'OTHER-RECEIPT'}),
        ]
        for source, changes in cases:
            with self.subTest(changes=changes):
                altered = {**source, **changes}
                self.receive(json.dumps(altered).encode(), status=409)
                self.assertEqual(self.exhibit(), baseline)
        self.receive(last_raw, show='Q02', status=409)
        self.receive(b'not json', status=400)
        self.assertEqual(self.exhibit(), baseline)
        final = self.receive(last_raw).json()
        self.assertTrue(final['coverage']['ready'])
        self.assertEqual(len(final['receipts']), 2)

    def test_missing_seam(self):
        _, raw = self.sewn_file('A', 'C', 'S-AC')
        self.assertIn('欠缝 C–D', self.receive(raw, browser=True).text)
        denied = self.release(status=409).json()
        self.assertEqual(denied['coverage']['missing'], [['C', 'D']])
        self.assertEqual(self.exhibit()['items'], [])
        self.assertEqual(len(self.exhibit()['receipts']), 1)

    def test_exact_seam(self):
        _, a_c = self.sewn_file('C', 'A', 'S-CA')
        _, b_d = self.sewn_file('B', 'D', 'S-BD')
        self.receive(a_c)
        result = self.receive(b_d).json()
        self.assertEqual(result['coverage']['matched'], [{'seam': ['A', 'C'], 'receipt_id': json.loads(a_c)['receipt_id']}])
        self.assertEqual(result['coverage']['missing'], [['C', 'D']])
        self.assertEqual(len(result['receipts']), 2)
        self.release(status=409)
        self.assertEqual(self.exhibit()['items'], [])

    def test_fixed_release(self):
        a_c, a_c_raw = self.sewn_file('A', 'C', 'S-AC')
        c_d, c_d_raw = self.sewn_file('C', 'D', 'S-CD')
        self.receive(a_c_raw)
        self.receive(c_d_raw)
        signed = self.release().json()
        self.assertEqual([row['seam'] for row in signed['seams']], [['A', 'C'], ['C', 'D']])
        for row, ticket, raw in zip(signed['seams'], [a_c, c_d], [a_c_raw, c_d_raw]):
            receipt = json.loads(raw)
            self.assertEqual((row['ticket_id'], row['receipt_id'], row['issuance'], row['face']),
                             (ticket['ticket_id'], receipt['receipt_id'], ticket['issuance'], 'reversed'))
            self.assertEqual((row['left'], row['right']), (ticket['left'], ticket['right']))
        self.add_piece('A', front='后来画上金线', pattern='++++')
        self.restart_teacher()
        current = self.expect(self.teacher.get('/pieces', show=SHOW)).json()['pieces'][0]
        self.assertEqual(current['pattern'], '++++')
        lookup = self.expect(self.teacher.get('/show', item_id=signed['item_id'])).json()
        self.assertEqual(lookup, signed)
        browser = self.expect(self.teacher.get('/show', item_id=signed['item_id'], browser=True)).text
        self.assertIn('靛布细点', browser)
        self.assertNotIn('后来画上金线', browser)
        self.assertIn(json.loads(a_c_raw)['receipt_id'], browser)

    def test_first_valid_receipt(self):
        _, old_issue = self.sewn_file('A', 'C', 'S-OLD')
        _, first_arrival = self.sewn_file('C', 'A', 'S-FIRST')
        _, remaining = self.sewn_file('C', 'D', 'S-CD')
        self.receive(first_arrival)
        self.receive(old_issue)
        self.receive(remaining)
        row = self.release().json()['seams'][0]
        self.assertEqual(row['seam'], ['A', 'C'])
        self.assertEqual(row['receipt_id'], json.loads(first_arrival)['receipt_id'])
        self.assertEqual((row['left']['piece_id'], row['right']['piece_id']), ('C', 'A'))
        original = json.loads(old_issue)
        view = self.expect(self.teacher.get('/received', receipt_id=original['receipt_id'])).json()
        self.assertEqual(view['receipt'], original)

    def test_unknown_release(self):
        self.expect(self.teacher.get('/show', item_id='E999999'), 404)
        self.expect(self.teacher.post('/release', {'show': SHOW}), 400)
        self.assertEqual(self.exhibit()['items'], [])

    def test_seed_restart(self):
        _, first = self.sewn_file('A', 'C', 'S-AC')
        _, last = self.sewn_file('C', 'D', 'S-CD')
        self.receive(first)
        self.receive(last)
        signed = self.release().json()
        self.add_piece('A', pattern='新增白线')
        self.observe('M-AC', 'A', 'C', 'reversed')
        measure = self.expect(self.teacher.get('/measure', show=SHOW)).json()
        pieces = self.expect(self.teacher.get('/pieces', show=SHOW)).json()
        tickets, exhibit, counts = self.tickets(), self.exhibit(), self.teacher_counts()
        self.restart_teacher(seed=True)
        self.assertEqual(self.teacher_counts(), counts)
        self.assertEqual(counts['initialized_workdays'], 1)
        self.assertEqual(self.expect(self.teacher.get('/measure', show=SHOW)).json(), measure)
        self.assertEqual(self.expect(self.teacher.get('/pieces', show=SHOW)).json(), pieces)
        self.assertEqual(self.tickets(), tickets)
        self.assertEqual(self.exhibit(), exhibit)
        self.assertEqual(self.expect(self.teacher.get('/show', item_id=signed['item_id'])).json(), signed)

    def test_install_worklist(self):
        for piece in ('A', 'B', 'C'):
            self.add_piece(piece, show='Q02')
        page = self.expect(self.teacher.get('/exhibit', show='Q02', browser=True))
        install = page.find_form('/requirements')
        self.release(show='Q02', status=409)
        data = {**install['hidden'], 'seams': 'B,A\nA,C'}
        expected = [['A', 'B'], ['A', 'C']]
        response = self.expect(self.teacher.post(install['action'], data)).json()
        self.assertEqual(response['coverage']['missing'], expected)
        replay = copy.deepcopy(data)
        replay['seams'] = 'C,A\nA,B'
        self.expect(self.teacher.post('/requirements', replay))
        self.expect(self.teacher.post('/requirements', {**data, 'seams': 'A,B'}), 409)
        self.assertEqual(self.exhibit('Q02')['coverage']['required'], expected)
