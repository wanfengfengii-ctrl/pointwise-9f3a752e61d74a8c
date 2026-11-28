import json
import unittest

from tests.http_fixture import SHOW, WorkdayCase


class WorkdayDemo(WorkdayCase):
    def test_workday(self):
        dealer = self.expect(self.teacher.get('/', browser=True))
        self.assertIn('Q01', dealer.text)
        review = self.preview('A', 'C', browser=True)
        self.assertIn('M-AB', review.text)
        self.assertIn('M-BC', review.text)
        proof = self.preview('A', 'C').json()
        first = self.issue('A', 'C')
        last = self.issue('C', 'D')
        for ticket in (first, last):
            self.load(ticket)
        self.teacher_station.stop()
        for ticket, operation in ((first, 'TABLE-AC'), (last, 'TABLE-CD')):
            loaded = self.expect(self.bench.get('/ticket', ticket_id=ticket['ticket_id'], browser=True))
            browser_form = loaded.find_form('/stitch')
            fields = {**browser_form['hidden'], 'operation': operation, 'face': 'reversed'}
            result = self.expect(self.bench.post(browser_form['action'], fields, browser=True))
            self.assertIn('下载实缝原执', result.text)
        first_file = self.receipt_file(first)
        last_file = self.receipt_file(last)
        self.start_teacher()
        self.assertIn('欠缝 C–D', self.receive(first_file, browser=True).text)
        denied = self.release(status=409).json()
        self.assertEqual(denied['coverage']['missing'], [['C', 'D']])
        self.assertEqual(self.exhibit()['items'], [])
        self.assertIn('齐备', self.receive(last_file, browser=True).text)
        ready = self.expect(self.teacher.get('/exhibit', show=SHOW, browser=True))
        release_form = ready.find_form('/release')
        signed = self.expect(self.teacher.post(release_form['action'], release_form['hidden']), 201).json()
        original_receipts = [json.loads(first_file), json.loads(last_file)]
        expected = {'face': 'reversed', 'numbers': ['M-AB', 'M-BC']}
        actual = {'face': proof['face'], 'numbers': [row['number'] for row in proof['evidence']]}
        issued = {'face': first['face'], 'numbers': [row['number'] for row in first['evidence']]}
        self.assertEqual(actual, expected)
        self.assertEqual(issued, expected)
        self.add_piece('A', front='布展后的新说明', pattern='+')
        self.restart_teacher(seed=True)
        lookup = self.expect(self.teacher.get('/show', item_id=signed['item_id'])).json()
        self.assertEqual(lookup, signed)
        verified = {'seams': [['A', 'C'], ['C', 'D']], 'faces': ['reversed', 'reversed'],
                    'receipts': [row['receipt_id'] for row in original_receipts],
                    'a_pattern': '##..\n##..\n..##\n..##'}
        displayed = {'seams': [row['seam'] for row in lookup['seams']],
                     'faces': [row['face'] for row in lookup['seams']],
                     'receipts': [row['receipt_id'] for row in lookup['seams']],
                     'a_pattern': lookup['seams'][0]['left']['pattern']}
        self.assertEqual(displayed, verified)
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'v1', 'input': {'pair': ['A', 'C'], 'readings': [['M-AB', 'same'], ['M-BC', 'reversed']]},
            'expected': expected, 'actual': actual, 'downstream_expected': expected, 'downstream_actual': issued,
            'code_paths': ['measure/orientation.py', 'measure/proofs.py', 'issue/tickets.py'],
            'oracle': '纸单 A–B 同向且 B–C 反向，沿 A、B、C 手算 0 XOR 1 = 1，按行进顺序核对纸单原号。'
        }, ensure_ascii=False, sort_keys=True))
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'v8', 'input': {'required': [['A', 'C'], ['C', 'D']], 'received': original_receipts,
                                      'later_a_pattern': '+'},
            'expected': [['C', 'D']], 'actual': denied['coverage']['missing'],
            'downstream_expected': verified, 'downstream_actual': displayed,
            'code_paths': ['bench/operations.py', 'exhibit/intake.py', 'exhibit/completeness.py', 'exhibit/releases.py'],
            'oracle': '用必展清单手工划去首件 A–C，再逐条比对展件与下载的实缝原执和样例中 A 的初始图样。'
        }, ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    unittest.main(verbosity=2)
