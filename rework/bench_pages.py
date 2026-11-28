from measure.orientation import face_label
from pieces.pages import render_piece_card
from rework.actions import (ActionRejected, download_seal, list_operations, list_receipts,
                            load_group, perform_action, read_receipt, read_state)
from rework.packages import up_label
from workbench import (Download, Page, form, hidden, html, input_field, link, section, select, url)


def _state_section(state):
    data = state.data()
    blocks = '、'.join('［' + '、'.join(block) + '］' for block in data['blocks'])
    pieces = ''.join(f'<li>{html(piece["piece_id"])} · 修订 {piece["revision"]} · '
                     f'{up_label(piece["up"])}</li>' for piece in data['pieces'])
    active_rows = []
    for row in data['active']:
        receipt = link(row['receipt_id'], url('/rework/receipt', group_id=data['group_id'],
                                              receipt_id=row['receipt_id']))
        active_rows.append(f'<li>{html(row["ticket_id"])} · 办理 {html(row["operation"])} · 原执 {receipt}</li>')
    active = ''.join(active_rows)
    status = '已封交' if data['sealed'] else '办理中'
    rows = (f'<p>状态标识 <strong>{html(data["seen"])}</strong> · {status}</p>'
            f'<p>当前拼块 {html(blocks)}</p><p>各片朝向</p><ul>{pieces}</ul>'
            f'<p>在件实缝</p>{"<ul>" + active + "</ul>" if active else "<p>无在件实缝</p>"}')
    return section('实办现况', rows)


def _action_forms(state):
    package = state.package
    if state.sealed:
        download = link('下载封交件', url('/rework/seal', seal_id=state.seal_id))
        return section('办理', f'<p>本组已封交，只能查阅或复领已办结果。</p><p>{download}</p>')
    common = hidden('group_id', package.group_id) + hidden('seen', state.seen)
    pieces = [(piece.piece_id, piece.piece_id) for piece in package.pieces]
    flip = form('/rework/action', common + hidden('action', 'flip') + input_field('operation', '办理号')
                + select('piece_id', '翻动片', pieces), '翻整块')
    tickets = [(ticket.ticket_id, f'{ticket.ticket_id} · {ticket.left.piece_id}–{ticket.right.piece_id} '
                                 f'· {face_label(ticket.face)}') for ticket in package.tickets]
    sew = form('/rework/action', common + hidden('action', 'sew') + input_field('operation', '办理号')
               + select('ticket_id', '原单', tickets), '实缝')
    if state.active:
        receipts = [(receipt.receipt_id, f'{receipt.operation} · {receipt.ticket_id}')
                    for receipt in state.active]
        undo = form('/rework/action', common + hidden('action', 'undo') + input_field('operation', '办理号')
                    + select('receipt_id', '在件原执', receipts), '拆缝')
    else:
        undo = '<p>无在件实缝可拆</p>'
    seal = form('/rework/action', common + hidden('action', 'seal') + input_field('operation', '办理号'), '封交')
    return section('办理', flip + sew + undo + seal)


def _history_section(conn, group_id):
    receipts = list_receipts(conn, group_id)
    operations = list_operations(conn, group_id)
    receipt_rows = ''.join(
        f'<li>{link(receipt.receipt_id, url("/rework/receipt", group_id=group_id, receipt_id=receipt.receipt_id))}'
        f' · 办理 {html(receipt.operation)} · 原单 {html(receipt.ticket_id)} · '
        f'{"在件" if active else "已拆"}</li>' for receipt, active in receipts)
    operation_rows = ''.join(f'<li>{html(row["operation"])} · {html(row["action"])}'
                             + (f' · {html(row["object"])}' if row['object'] else '') + '</li>'
                             for row in operations)
    body = (f'<p>实缝原执</p>{"<ul>" + receipt_rows + "</ul>" if receipts else "<p>尚无实缝</p>"}'
            f'<p>办理记录</p>{"<ol>" + operation_rows + "</ol>" if operations else "<p>尚无办理</p>"}')
    return section('办理记录', body)


def _package_section(package):
    tickets = ''.join(f'<li>{html(ticket.ticket_id)} · {html(ticket.left.piece_id)}–'
                      f'{html(ticket.right.piece_id)} · {face_label(ticket.face)} · '
                      f'发行 {html(ticket.issuance)}</li>' for ticket in package.tickets)
    cards = ''.join(render_piece_card(piece) for piece in package.pieces)
    required = package.required
    return section('冻结组件', f'<p>展样 {html(package.show)} · 指定 {html(required.piece_id)} '
                               f'{up_label(required.up)}</p><ul>{tickets}</ul>'
                               f'<div class="pieces">{cards}</div>')


def render_group_page(conn, group_id, *, alert='', notice='', status=200, extra=None):
    state = read_state(conn, group_id)
    package = state.package
    message = (f'<p role="alert">{html(alert)}</p>' if alert else '') + (f'<p>{html(notice)}</p>' if notice else '')
    body = (message + _state_section(state) + _action_forms(state)
            + _history_section(conn, package.group_id) + _package_section(package))
    data = {'group': package.data(), 'state': state.data(), 'seal_id': state.seal_id,
            'receipts': [{**receipt.data(), 'active': active}
                         for receipt, active in list_receipts(conn, package.group_id)],
            'operations': list(list_operations(conn, package.group_id))}
    if extra:
        data.update(extra)
    return Page(f'返缝组 {package.group_id}', body, data, status)


def handle_load(conn, request):
    package = load_group(conn, request.file('package'))
    return render_group_page(conn, package.group_id)


def handle_action(conn, values):
    try:
        state, result, replayed = perform_action(conn, values)
    except ActionRejected as rejected:
        return render_group_page(conn, rejected.state.package.group_id, alert=str(rejected),
                                 status=409, extra={'error': str(rejected)})
    notice = '复领办理结果' if replayed else '已办理'
    return render_group_page(conn, state.package.group_id, notice=notice, extra={'result': result})


def handle_receipt(conn, values):
    receipt, active, ticket = read_receipt(conn, values.get('group_id'), values.get('receipt_id'))
    evidence = '、'.join(row.number for row in ticket.evidence)
    body = (section('实缝原执', f'<p>原执 {html(receipt.receipt_id)} · 办理 {html(receipt.operation)} · '
                              f'{"在件" if active else "已拆"}</p>'
                              f'<p>片对 {html(receipt.left)}–{html(receipt.right)} · 片修订 '
                              f'{receipt.left_revision}、{receipt.right_revision} · {face_label(receipt.face)}</p>')
            + section('冻结原单出处', f'<p>原单 {html(ticket.ticket_id)} · 发行 {html(ticket.issuance)} · '
                                    f'校样 {ticket.measure_revision} · 量测 {html(evidence)}</p>')
            + f'<p>{link("返回返缝组", url("/rework/group", group_id=receipt.group_id))}</p>')
    data = {'receipt': receipt.data(), 'active': active, 'ticket': ticket.data()}
    return Page(f'返缝原执 {receipt.receipt_id}', body, data)


def handle_seal(conn, values):
    seal_id = values.get('seal_id')
    return Download(f'{seal_id}.json', download_seal(conn, seal_id))
