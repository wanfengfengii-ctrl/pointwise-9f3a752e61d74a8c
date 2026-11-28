import json
import unittest

from tests.http_fixture import SAMPLES, SHOW, Forms, WorkdayCase


def load_sample():
    return json.loads((SAMPLES / 'rework.json').read_text(encoding='utf-8'))


class ReworkCase(WorkdayCase):
    def setUp(self):
        super().setUp()
        self.sample = load_sample()
        self.seam_tickets = {}
        for left, right in self.sample['required_tickets']:
            ticket = self.issue(left, right)
            self.seam_tickets[frozenset((left, right))] = ticket

    def ticket_for(self, seam):
        return self.seam_tickets[frozenset(seam)]['ticket_id']

    def open_group(self, *, status=201, show=SHOW, tickets=None, piece_id=None, up=None):
        if tickets is None:
            tickets = [ticket['ticket_id'] for ticket in self.seam_tickets.values()]
        face = self.sample['required_face']
        fields = {'show': show, 'tickets': ','.join(tickets),
                  'piece_id': piece_id or face['piece_id'], 'up': up or face['up']}
        reply = self.expect(self.teacher.post('/rework/open', fields), status)
        return reply.json() if status == 201 else reply

    def group_file(self, group_id):
        reply = self.expect(self.teacher.get('/rework/package', group_id=group_id))
        self.assertIn('attachment', reply.headers['Content-Disposition'])
        return reply.body

    def load_group(self, group):
        return self.expect(self.bench.upload('/rework/load', 'package',
                                             self.group_file(group['group_id']))).json()

    def state(self, group_id):
        return self.expect(self.bench.get('/rework/group', group_id=group_id)).json()['state']

    def act(self, group_id, seen, operation, action, *, status=200, **obj):
        fields = {'group_id': group_id, 'seen': seen, 'operation': operation, 'action': action, **obj}
        return self.expect(self.bench.post('/rework/action', fields), status)

    def run_steps(self, group_id, steps, receipts=None):
        receipts = {} if receipts is None else receipts
        results = {}
        seens = {}
        state = self.state(group_id)
        for step in steps:
            obj = {}
            if step['action'] == 'flip':
                obj['piece_id'] = step['piece_id']
            elif step['action'] == 'sew':
                obj['ticket_id'] = self.ticket_for(step['seam'])
            elif step['action'] == 'undo':
                obj['receipt_id'] = receipts[step['receipt_operation']]
            seens[step['operation']] = state['seen']
            reply = self.act(group_id, state['seen'], step['operation'], step['action'], **obj).json()
            state = reply['state']
            results[step['operation']] = reply['result']
            if step['action'] == 'sew':
                receipts[step['operation']] = reply['result']['receipt_id']
        return state, receipts, results, seens

    def check_state(self, state, expected):
        if 'blocks' in expected:
            self.assertEqual(state['blocks'], expected['blocks'])
        ups = {piece['piece_id']: piece['up'] for piece in state['pieces']}
        self.assertEqual(ups, expected['up'])
        self.assertEqual([row['operation'] for row in state['active']], expected['active_operations'])

    def seal_file(self, seal_id):
        reply = self.expect(self.bench.get('/rework/seal', seal_id=seal_id))
        self.assertIn('attachment', reply.headers['Content-Disposition'])
        return reply.body

    def receive_seal(self, group_id, raw, *, status=200, browser=False):
        page = self.expect(self.teacher.get('/rework/group', group_id=group_id, browser=True))
        upload = page.find_form('/rework/receive')
        self.assertEqual(upload['enctype'], 'multipart/form-data')
        return self.expect(self.teacher.upload(upload['action'], upload['files'][0], raw,
                                               fields=upload['hidden'], browser=browser), status)

    def release_group(self, group_id, *, status=201):
        fields = {'group_id': group_id, 'confirm': '1'}
        return self.expect(self.teacher.post('/rework/release', fields), status)

    def teacher_group(self, group_id):
        return self.expect(self.teacher.get('/rework/group', group_id=group_id)).json()


class ReworkDemo(ReworkCase):
    def test_rework_branches(self):
        sample = self.sample
        # 共同前序：直接支的组装组后先办到拆缝，旧页新办须拒绝
        direct_group = self.open_group()
        loaded = self.load_group(direct_group)
        initial_ups = {piece['piece_id']: piece['up'] for piece in loaded['state']['pieces']}
        self.assertEqual(initial_ups, {'A': 'front', 'C': 'front', 'D': 'front'})
        self.assertEqual(loaded['state']['blocks'], [['A'], ['C'], ['D']])
        group_id = direct_group['group_id']
        state, receipts, _, _ = self.run_steps(group_id, sample['before_branches'][:-1])
        stale_seen = state['seen']
        state, receipts, _, _ = self.run_steps(group_id, sample['before_branches'][-1:], receipts)
        self.check_state(state, sample['after_undo'])
        stale = self.act(group_id, stale_seen, 'STALE-1', 'flip', piece_id='A', status=409).json()
        self.assertEqual(stale['state'], state)
        # 第一支：直接重缝，两个反向都成立，但 A 是反面
        state, receipts, results, seens = self.run_steps(group_id, sample['direct']['actions'], receipts)
        self.check_state(state, sample['direct'])
        sealed_flip = self.act(group_id, state['seen'], 'F9', 'flip', piece_id='A', status=409).json()
        self.assertTrue(sealed_flip['state']['sealed'])
        direct_seal = self.seal_file(results['S1']['seal_id'])
        direct_received = self.receive_seal(group_id, direct_seal).json()
        self.assertFalse(direct_received['coverage']['ready'])
        self.assertEqual(direct_received['coverage']['actual_up'], 'back')
        denied = self.release_group(group_id, status=409).json()
        self.assertEqual(denied['coverage']['actual_up'], 'back')
        self.assertIsNone(self.teacher_group(group_id)['item_id'])
        # 第二支：翻两块再重缝，网页表单走完整流程；装组后关教师台断联办理
        turned_group = self.open_group()
        turned_id = turned_group['group_id']
        self.load_group(turned_group)
        self.teacher_station.stop()
        page = self.expect(self.bench.get('/rework/group', group_id=turned_id, browser=True))
        turned_receipts = {}
        turned_seens = {}
        for step in sample['before_branches'] + sample['turned']['actions']:
            forms = [item for item in Forms(page.text).found
                     if item['action'] == '/rework/action' and item['hidden'].get('action') == step['action']]
            self.assertEqual(len(forms), 1)
            form = forms[0]
            obj = {}
            if step['action'] == 'flip':
                obj['piece_id'] = step['piece_id']
            elif step['action'] == 'sew':
                obj['ticket_id'] = self.ticket_for(step['seam'])
            elif step['action'] == 'undo':
                obj['receipt_id'] = turned_receipts[step['receipt_operation']]
            turned_seens[step['operation']] = form['hidden']['seen']
            page = self.expect(self.bench.post(form['action'],
                                               {**form['hidden'], 'operation': step['operation'], **obj},
                                               browser=True))
            current = self.state(turned_id)
            if step['action'] == 'sew':
                active = {row['operation']: row['receipt_id'] for row in current['active']}
                turned_receipts[step['operation']] = active[step['operation']]
        self.check_state(current, sample['turned'])
        group_view = self.expect(self.bench.get('/rework/group', group_id=turned_id)).json()
        turned_seal = self.seal_file(group_view['seal_id'])
        self.start_teacher()
        received = self.receive_seal(turned_id, turned_seal, browser=True)
        self.assertIn('可签展', received.text)
        release_form = self.expect(self.teacher.get('/rework/group', group_id=turned_id, browser=True)
                                   ).find_form('/rework/release')
        signed = self.expect(self.teacher.post(release_form['action'], release_form['hidden']), 201).json()
        signed_ups = {piece['piece_id']: piece['up'] for piece in signed['pieces']}
        self.assertEqual(signed_ups, sample['turned']['up'])
        self.assertEqual([row['operation'] for row in signed['active']], ['AC2', 'CD1'])
        self.assertEqual([row['receipt_id'] for row in signed['active']],
                         [turned_receipts['AC2'], turned_receipts['CD1']])
        self.assertEqual(signed['group_id'], turned_id)
        # 原来的 AC1 已拆仍可查，含冻结原单出处
        old = self.expect(self.bench.get('/rework/receipt', group_id=turned_id,
                                         receipt_id=turned_receipts['AC1'])).json()
        self.assertFalse(old['active'])
        self.assertEqual(old['receipt']['operation'], 'AC1')
        self.assertEqual(old['ticket']['ticket_id'], self.ticket_for(['A', 'C']))
        self.assertEqual([row['number'] for row in old['ticket']['evidence']], ['M-AB', 'M-BC'])
        # 重开两台后同号同参可重领，封交件和展件按原号领取
        self.restart_teacher()
        self.restart_bench()
        replay = self.act(turned_id, turned_seens['AC2'], 'AC2', 'sew',
                          ticket_id=self.ticket_for(['A', 'C'])).json()
        self.assertEqual(replay['result']['receipt_id'], turned_receipts['AC2'])
        replay_seal = self.act(turned_id, turned_seens['S1'], 'S1', 'seal').json()
        self.assertEqual(replay_seal['result']['seal_id'], group_view['seal_id'])
        changed = self.act(turned_id, turned_seens['AC2'], 'AC2', 'sew',
                           ticket_id=self.ticket_for(['C', 'D']), status=409).json()
        self.assertIn('state', changed)
        self.assertEqual(self.seal_file(group_view['seal_id']), turned_seal)
        lookup = self.expect(self.teacher.get('/rework/show', item_id=signed['item_id'])).json()
        self.assertEqual(lookup, signed)
        self.assertEqual([row['issuance'] for row in lookup['active']],
                         [self.seam_tickets[frozenset(('A', 'C'))]['issuance'],
                          self.seam_tickets[frozenset(('C', 'D'))]['issuance']])
        self.assertEqual([len(row['evidence']) for row in lookup['active']], [2, 1])
        browser = self.expect(self.teacher.get('/rework/show', item_id=signed['item_id'], browser=True)).text
        for label in ('正面朝上', '反面朝上', 'M-AB', 'M-CD', turned_receipts['AC2']):
            self.assertIn(label, browser)
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'r1',
            'input': {'branch': 'direct', 'required_face': sample['required_face'],
                      'actions': sample['before_branches'] + sample['direct']['actions']},
            'expected': {'up': sample['direct']['up'], 'can_release': False},
            'actual': {'up': {piece['piece_id']: piece['up'] for piece in stale['state']['pieces']},
                       'can_release': direct_received['coverage']['ready']},
            'downstream_expected': {'release_status': 409, 'actual_up': 'back'},
            'downstream_actual': {'release_status': 409, 'actual_up': denied['coverage']['actual_up']},
            'code_paths': ['rework/actions.py', 'rework/intake.py', 'rework/pages.py'],
            'oracle': '按样例手算翻缝拆后 A 反面朝上，与指定的正面朝上不符，签展须拒签。'
        }, ensure_ascii=False, sort_keys=True))
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'r2',
            'input': {'branch': 'turned', 'required_face': sample['required_face'],
                      'actions': sample['before_branches'] + sample['turned']['actions']},
            'expected': {'up': sample['turned']['up'], 'can_release': True},
            'actual': {'up': signed_ups, 'can_release': True},
            'downstream_expected': {'active_operations': ['AC2', 'CD1'], 'undone_ac1_queryable': True},
            'downstream_actual': {'active_operations': [row['operation'] for row in signed['active']],
                                  'undone_ac1_queryable': not old['active']},
            'code_paths': ['rework/actions.py', 'rework/intake.py', 'rework/pages.py'],
            'oracle': '翻转 A 与 C 所在两块再重缝，签出 A、D 正面、C 反面，在件 AC2、CD1，AC1 已拆仍可查。'
        }, ensure_ascii=False, sort_keys=True))


class ReworkEdgeTests(ReworkCase):
    def test_open_validation(self):
        ticket_ids = [ticket['ticket_id'] for ticket in self.seam_tickets.values()]
        self.open_group(tickets=ticket_ids[:1], status=409)  # 缺少必展原单
        other = self.issue('B', 'D')
        self.open_group(tickets=[ticket_ids[0], other['ticket_id']], status=409)  # 原单错归
        twin = self.issue('A', 'C')
        self.open_group(tickets=[ticket_ids[0], twin['ticket_id']], status=409)  # 同一接缝多张原单
        self.open_group(piece_id='B', status=409)  # 指定片不在组件
        self.open_group(up='sideways', status=400)
        self.open_group(tickets=[*ticket_ids, 'T999999'], status=404)
        self.assertEqual(self.tickets(), list(self.seam_tickets.values()) + [other, twin])
        # 同片修订相冲突：重登记 C 后另发 C–D
        self.add_piece('C', front='换面后的赭布')
        newer = self.issue('C', 'D')
        self.open_group(tickets=[ticket_ids[0], newer['ticket_id']], status=409)
        # 未固定工作单的展样不能开组
        for piece in ('A', 'C'):
            self.add_piece(piece, show='Q02')
        fields = {'show': 'Q02', 'tickets': ticket_ids[0], 'piece_id': 'A', 'up': 'front'}
        self.expect(self.teacher.post('/rework/open', fields), 409)
        self.assertEqual(self.expect(self.teacher.get('/rework', show=SHOW)).json()['groups'], [])

    def test_action_conflicts(self):
        group = self.open_group()
        group_id = group['group_id']
        self.load_group(group)
        state = self.state(group_id)
        # 初始全正面，反向原单关系不合
        reply = self.act(group_id, state['seen'], 'X1', 'sew',
                         ticket_id=self.ticket_for(['A', 'C']), status=409).json()
        self.assertEqual(reply['state'], state)
        # 未知对象与格式
        self.act(group_id, state['seen'], 'X1', 'flip', piece_id='Z', status=409)
        self.act(group_id, state['seen'], 'X1', 'sew', ticket_id='T999999', status=409)
        self.act(group_id, state['seen'], 'X1', 'undo', receipt_id='R-unknown', status=409)
        self.act(group_id, state['seen'], 'X1', 'dance', status=400)
        self.expect(self.bench.post('/rework/action', {'group_id': group_id, 'operation': 'X1',
                                                       'action': 'seal'}), 400)
        self.act('G999999', state['seen'], 'X1', 'seal', status=404)
        # 正常办理后：同号改参 409，同号同参复领
        state, receipts, _, seens = self.run_steps(group_id, self.sample['before_branches'][:2])
        self.act(group_id, seens['F1'], 'F1', 'flip', piece_id='D', status=409)
        replay = self.act(group_id, seens['AC1'], 'AC1', 'sew', ticket_id=self.ticket_for(['A', 'C'])).json()
        self.assertEqual(replay['result']['receipt_id'], receipts['AC1'])
        # 重复实缝在件的同一原单
        self.act(group_id, self.state(group_id)['seen'], 'X2', 'sew',
                 ticket_id=self.ticket_for(['A', 'C']), status=409)
        # 拆缝后再拆同一原执
        state = self.state(group_id)
        self.act(group_id, state['seen'], 'U1', 'undo', receipt_id=receipts['AC1'])
        self.act(group_id, self.state(group_id)['seen'], 'U2', 'undo',
                 receipt_id=receipts['AC1'], status=409)
        # 拆后可重缝同一原单，得到新原执号
        state = self.state(group_id)
        again = self.act(group_id, state['seen'], 'AC2', 'sew',
                         ticket_id=self.ticket_for(['A', 'C'])).json()
        self.assertNotEqual(again['result']['receipt_id'], receipts['AC1'])
        old = self.expect(self.bench.get('/rework/receipt', group_id=group_id,
                                         receipt_id=receipts['AC1'])).json()
        self.assertFalse(old['active'])
        self.expect(self.bench.get('/rework/receipt', group_id=group_id, receipt_id='R-unknown'), 404)
        self.expect(self.bench.get('/rework/seal', seal_id='S-unknown'), 404)
        self.expect(self.bench.get('/rework/group', group_id='G999999'), 404)

    def test_reload_and_tampered_package(self):
        group = self.open_group()
        group_id = group['group_id']
        package = self.group_file(group_id)
        self.load_group(group)
        self.run_steps(group_id, self.sample['before_branches'][:1])
        # 重复装入原组件可查看现况
        reloaded = self.expect(self.bench.upload('/rework/load', 'package', package)).json()
        self.assertEqual(reloaded['state'], self.state(group_id))
        # 同号异文 409
        changed = json.loads(package)
        changed['required']['up'] = 'back'
        self.expect(self.bench.upload('/rework/load', 'package', json.dumps(changed).encode()), 409)
        self.expect(self.bench.upload('/rework/load', 'package', b'not-json'), 400)
        self.assertEqual(self.state(group_id), reloaded['state'])

    def test_spliced_seal_rejected(self):
        group = self.open_group()
        group_id = group['group_id']
        self.load_group(group)
        state, receipts, results, _ = self.run_steps(
            group_id, self.sample['before_branches'] + self.sample['turned']['actions'])
        genuine = json.loads(self.seal_file(results['S1']['seal_id']))
        # 把在件的 AC2 换成真有其件但已拆的 AC1，其他封交依据不变
        spliced = json.loads(json.dumps(genuine))
        for row in spliced['active']:
            if row['operation'] == 'AC2':
                row['receipt_id'] = receipts['AC1']
        self.receive_seal(group_id, json.dumps(spliced).encode(), status=409)
        self.assertIsNone(self.teacher_group(group_id)['seal'])
        # 错组文件与普通实缝原执同样退回
        other_group = self.open_group()
        self.receive_seal(other_group['group_id'], json.dumps(genuine).encode(), status=409)
        ticket = self.seam_tickets[frozenset(('A', 'C'))]
        self.load(ticket)
        self.stitch(ticket, 'PLAIN-AC')
        self.receive_seal(group_id, self.receipt_file(ticket), status=400)
        self.assertIsNone(self.teacher_group(group_id)['seal'])
        # 真件可点收，重复点收同件幂等
        first = self.receive_seal(group_id, json.dumps(genuine).encode()).json()
        second = self.receive_seal(group_id, json.dumps(genuine).encode()).json()
        self.assertEqual(first['coverage'], second['coverage'])
        self.assertTrue(first['coverage']['ready'])

    def test_missing_seam_seal_cannot_release(self):
        group = self.open_group()
        group_id = group['group_id']
        self.load_group(group)
        # 共同前序后只剩 CD1 在件，直接封交仍缺 A–C
        state, receipts, results, _ = self.run_steps(group_id, self.sample['before_branches']
                                                     + [{'action': 'seal', 'operation': 'S1'}])
        raw = self.seal_file(results['S1']['seal_id'])
        # 普通实缝原执不能补上返缝组的欠项
        ticket = self.seam_tickets[frozenset(('A', 'C'))]
        self.load(ticket)
        self.stitch(ticket, 'PLAIN-AC')
        self.receive(self.receipt_file(ticket))
        received = self.receive_seal(group_id, raw).json()
        self.assertEqual(received['coverage']['missing'], [['A', 'C']])
        denied = self.release_group(group_id, status=409).json()
        self.assertEqual(denied['coverage']['missing'], [['A', 'C']])
        self.assertIsNone(self.teacher_group(group_id)['item_id'])
        self.expect(self.teacher.get('/rework/show', item_id='W999999'), 404)

    def test_release_replay_and_lineage(self):
        group = self.open_group()
        group_id = group['group_id']
        self.load_group(group)
        _, _, results, _ = self.run_steps(group_id, self.sample['before_branches']
                                          + self.sample['turned']['actions'])
        self.receive_seal(group_id, self.seal_file(results['S1']['seal_id']))
        signed = self.release_group(group_id).json()
        again = self.release_group(group_id, status=200).json()
        self.assertEqual(again, signed)
        for row, seam in zip(signed['active'], (('A', 'C'), ('C', 'D'))):
            ticket = self.seam_tickets[frozenset(seam)]
            self.assertEqual((row['ticket_id'], row['issuance'], row['measure_revision']),
                             (ticket['ticket_id'], ticket['issuance'], ticket['measure_revision']))
            self.assertEqual((row['left']['piece_id'], row['right']['piece_id']), seam)
            self.assertEqual([item['number'] for item in row['evidence']],
                             [item['number'] for item in ticket['evidence']])
        # 改动工作图后展件仍按签展时冻结
        self.add_piece('A', front='签展后的新说明', pattern='++')
        self.restart_teacher()
        lookup = self.expect(self.teacher.get('/rework/show', item_id=signed['item_id'])).json()
        self.assertEqual(lookup, signed)
        page = self.expect(self.teacher.get('/rework/show', item_id=signed['item_id'], browser=True)).text
        self.assertIn('靛布细点', page)
        self.assertNotIn('签展后的新说明', page)


if __name__ == '__main__':
    unittest.main(verbosity=2)
