import json

from tests.http_fixture import SHOW, SAMPLES, WorkdayCase


def evidence_numbers(record):
    return [row['number'] for row in record['evidence']]


def candidate(proof, face='same'):
    return {'show': proof['show'], 'measure_revision': proof['measure_revision'],
            'left': f'{proof["show"]}/{proof["left"]["piece_id"]}',
            'right': f'{proof["show"]}/{proof["right"]["piece_id"]}',
            'left_revision': proof['left']['revision'], 'right_revision': proof['right']['revision'],
            'face': face}


class PreparationTests(WorkdayCase):
    def test_indirect_orientation(self):
        view = self.preview('A', 'C').json()
        self.assertEqual((view['status'], view['face'], evidence_numbers(view)),
                         ('resolved', 'reversed', ['M-AB', 'M-BC']))
        ticket = self.issue('A', 'C')
        self.assertEqual((ticket['left']['piece_id'], ticket['right']['piece_id'], ticket['face']),
                         ('A', 'C', 'reversed'))
        self.assertEqual(evidence_numbers(ticket), ['M-AB', 'M-BC'])
        self.assertEqual(ticket['measure_revision'], view['measure_revision'])
        self.assertEqual(json.loads(self.ticket_file(ticket)), ticket)

    def test_same_pattern_and_registration_fields(self):
        listing = self.expect(self.teacher.get('/pieces', show=SHOW)).json()['pieces']
        pieces = {piece['piece_id']: piece for piece in listing}
        self.assertEqual(pieces['A']['pattern'], pieces['D']['pattern'])
        self.assertNotEqual(pieces['A']['revision'], pieces['D']['revision'])
        self.assertEqual((pieces['A']['front'], pieces['A']['back']), ('靛布细点', '浅灰疏线'))
        self.assertEqual((pieces['D']['front'], pieces['D']['back']), ('朱布细点', '素布方格'))
        markup = self.expect(self.teacher.get('/measure', show=SHOW, browser=True)).text
        self.assertIn('value="Q01/A"', markup)
        self.assertIn('value="Q01/D"', markup)
        required = {'show': SHOW, 'piece_id': 'A', 'front': '新正面', 'back': '新反面', 'pattern': '##'}
        before = self.teacher_counts()
        for field in required:
            with self.subTest(field=field):
                incomplete = {key: value for key, value in required.items() if key != field}
                self.expect(self.teacher.post('/pieces', incomplete), 400)
        self.assertEqual(self.teacher_counts(), before)
        self.assertEqual(self.expect(self.teacher.get('/pieces', show=SHOW)).json()['pieces'], listing)

    def test_double_reverse(self):
        view = self.preview('B', 'D').json()
        self.assertEqual(view['face'], 'same')
        self.assertEqual(evidence_numbers(view), ['M-BC', 'M-CD'])
        ticket = self.issue('B', 'D')
        self.assertEqual(ticket['face'], 'same')
        self.assertEqual(evidence_numbers(ticket), ['M-BC', 'M-CD'])

    def test_missing_path(self):
        self.add_piece('E')
        view = self.preview('A', 'E').json()
        self.assertEqual((view['status'], view['face'], view['evidence']), ('missing', None, []))
        markup = self.preview('A', 'E', browser=True).text
        self.assertIn('欠据', markup)
        self.assertNotIn('action="/issue"', markup)
        response = self.expect(self.teacher.post('/issue', candidate(view)), 409)
        self.assertEqual(response.json()['proof_status'], 'missing')
        self.assertEqual(self.tickets(), [])

    def test_conflicting_measurements(self):
        original = self.issue('A', 'C')
        self.observe('M-AC', 'A', 'C', 'same')
        view = self.preview('A', 'C').json()
        self.assertEqual((view['status'], view['face']), ('conflict', None))
        self.assertEqual(set(evidence_numbers(view)), {'M-AB', 'M-BC', 'M-AC'})
        markup = self.preview('A', 'C', browser=True).text
        self.assertIn('矛盾', markup)
        self.assertNotIn('action="/issue"', markup)
        rejected = self.expect(self.teacher.post('/issue', candidate(view)), 409).json()
        self.assertEqual(rejected['proof_status'], 'conflict')
        self.assertEqual(self.tickets(), [original])

    def test_observation_boundaries_and_unknown_revision(self):
        self.add_piece('X', show='Q02')
        baseline = self.expect(self.teacher.get('/measure', show=SHOW)).json()
        counts = self.teacher_counts()
        self.observe('M-UNKNOWN', 'A', 'Z', 'same', status=404)
        self.observe('M-OTHER', 'A', 'Q02/X', 'same', status=409)
        self.observe('M-FACE', 'A', 'B', 'sideways', status=400)
        self.observe('M-SAME', 'A', 'A', 'same', status=400)
        self.observe('M-AB', 'A', 'B', 'same', status=409)
        self.preview('A', 'C', revision=99999, status=404)
        self.assertEqual(self.expect(self.teacher.get('/measure', show=SHOW)).json(), baseline)
        self.assertEqual(self.teacher_counts(), counts)

    def test_stale_confirmation(self):
        form = self.preview('A', 'C', browser=True).find_form('/issue')['hidden']
        original_revision = int(form['measure_revision'])
        self.observe('M-AC', 'A', 'C', 'reversed')
        self.assertEqual(self.preview('A', 'C').json()['face'], 'reversed')
        self.expect(self.teacher.post('/issue', form), 409)
        self.assertEqual(self.tickets(), [])
        old_view = self.preview('A', 'C', revision=original_revision).json()
        self.assertEqual(evidence_numbers(old_view), ['M-AB', 'M-BC'])
        new_ticket = self.issue('A', 'C')
        self.assertGreater(new_ticket['measure_revision'], original_revision)
        self.assertEqual(evidence_numbers(new_ticket), ['M-AC'])

    def test_stale_piece_revision(self):
        form = self.preview('A', 'C', browser=True).find_form('/issue')['hidden']
        new_piece = self.add_piece('A', front='加线后的靛布')
        rejected = self.expect(self.teacher.post('/issue', form), 409).json()
        self.assertIn('片修订', rejected['error'])
        self.assertEqual(self.tickets(), [])
        ticket = self.issue('A', 'C')
        self.assertEqual(ticket['left'], new_piece)
        self.assertEqual(ticket['measure_revision'], int(form['measure_revision']))

    def test_issued_lineage(self):
        ticket = self.issue('A', 'C')
        held = self.ticket_file(ticket)
        self.observe('M-AC', 'A', 'C', 'reversed')
        self.add_piece('A', front='后来登记的靛布')
        self.assertEqual(evidence_numbers(self.preview('A', 'C').json()), ['M-AC'])
        self.assertEqual(self.tickets(), [ticket])
        self.assertEqual(self.ticket_file(ticket), held)
        self.assertEqual(evidence_numbers(json.loads(held)), ['M-AB', 'M-BC'])

    def test_ordered_tie_and_unrelated_conflict(self):
        slip = json.loads((SAMPLES / 'measurement-slip.json').read_text(encoding='utf-8'))
        for row in reversed(slip['readings']):
            self.observe(row['number'], row['left'], row['right'], row['face'], show=slip['show'])
        for piece in ('E', 'F', 'G'):
            self.add_piece(piece)
        self.observe('M-EF', 'E', 'F', 'same')
        self.observe('M-FG', 'F', 'G', 'same')
        self.observe('M-EG', 'E', 'G', 'reversed')
        self.assertEqual(self.preview('E', 'G').json()['status'], 'conflict')
        self.assertEqual(evidence_numbers(self.preview('A', 'C').json()), ['M-AB', 'M-BC'])
        self.assertEqual(evidence_numbers(self.preview('C', 'A').json()), ['M-BC', 'M-AB'])
        self.assertEqual(evidence_numbers(self.issue('A', 'C')), ['M-AB', 'M-BC'])
