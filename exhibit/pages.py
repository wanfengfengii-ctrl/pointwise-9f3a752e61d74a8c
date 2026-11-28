from exhibit.completeness import calculate_coverage
from exhibit.intake import init_intake, list_received_receipts, read_received_receipt, receive_receipt
from exhibit.releases import init_releases, list_show_items, lookup_show, release_show
from exhibit.requirements import init_requirements, install_show_requirements
from measure.orientation import face_label
from pieces.pages import render_piece_card
from pieces.revisions import PieceRevision
from workbench import Page, Problem, file_field, form, hidden, html, identifier, input_field, link, section, text, textarea, url


def initialize_exhibit(conn):
    init_requirements(conn)
    init_intake(conn)
    init_releases(conn)


def _worklist(show):
    controls = hidden('show', show) + textarea('seams', '每行一条必展接缝，输入两个片号并用英文逗号隔开')
    return section('展览组工作单', form('/requirements', controls, '固定必展接缝'))


def _render_coverage(coverage):
    matched = ''.join(f'<li>{html(seam.left)}–{html(seam.right)} · 原执 {html(received.receipt.receipt_id)}</li>'
                      for seam, received in coverage.matched)
    if not coverage.required:
        return '<p>尚未安装必展接缝工作单</p>'
    missing = '、'.join(f'{seam.left}–{seam.right}' for seam in coverage.missing)
    status = '<p><strong>齐备</strong></p>' if coverage.ready else f'<p role="alert">欠缝 {html(missing)}</p>'
    return status + (f'<ul>{matched}</ul>' if matched else '')


def render_intake_page(conn, show, selected=None):
    coverage = calculate_coverage(conn, show)
    received = list_received_receipts(conn, show)
    exhibits = list_show_items(conn, show)
    upload = form('/receive', hidden('show', show) + file_field('receipt', '实缝原执文件'), '点收原执', upload=True)
    sign = form('/release', hidden('show', show) + hidden('confirm', '1'), '确认签出展件') if coverage.ready else ''
    message = f'<p>已点收原执 {html(selected.receipt.receipt_id)}</p>' if selected else ''
    intake_links = ''.join(f'<li>{link(row.receipt.receipt_id, url("/received", receipt_id=row.receipt.receipt_id))}</li>'
                           for row in received)
    item_links = ''.join(f'<li>{link(item_id, url("/show", item_id=item_id))}</li>' for item_id in exhibits)
    lookup = form('/show', input_field('item_id', '展件号'), '查展件', method='get')
    body = (section('必展接缝', _render_coverage(coverage) + sign)
            + section('点收回件', message + upload + (f'<ul>{intake_links}</ul>' if intake_links else ''))
            + section('已签展件', lookup + (f'<ul>{item_links}</ul>' if item_links else '')))
    if not coverage.required:
        body += _worklist(show)
    data = {'show': show, 'coverage': coverage.data(), 'receipts': [row.data() for row in received], 'items': exhibits}
    if selected:
        data['received'] = selected.data()
    return Page(f'展样 {show} · 点收与交展', body, data)


def render_show_item(conn, item, status=200):
    data = item.data(conn)
    cards = []
    for seam in data['seams']:
        left, right = seam['seam']
        ticket = link(seam['ticket_id'], url('/ticket', ticket_id=seam['ticket_id']))
        receipt = link(seam['receipt_id'], url('/received', receipt_id=seam['receipt_id']))
        evidence = '、'.join(row['number'] for row in seam['evidence'])
        info = (f'<p>实际缝面 {face_label(seam["face"])} · 原单 {ticket} · 发行 {html(seam["issuance"])} '
                f'· 原执 {receipt} · 办理 {html(seam["operation"])}</p>'
                f'<p>校样 {seam["measure_revision"]} · 量测 {html(evidence)}</p>')
        pieces = render_piece_card(PieceRevision.from_data(seam['left'])) + render_piece_card(PieceRevision.from_data(seam['right']))
        cards.append(section(f'接缝 {left}–{right}', info + f'<div class="pieces">{pieces}</div>'))
    back = link('返回点收与交展', url('/exhibit', show=item.show))
    return Page(f'展件 {item.item_id} · {item.show}', ''.join(cards) + f'<p>{back}</p>', data, status)


def handle_receive(conn, request):
    show = identifier(request.values.get('show'), '展样号')
    received = receive_receipt(conn, show, request.file('receipt'))
    return render_intake_page(conn, show, received)


def handle_release(conn, values):
    if values.get('confirm') != '1':
        raise Problem(400, '须确认交展')
    return render_show_item(conn, release_show(conn, values.get('show')), 201)


def handle_lookup(conn, values):
    return render_show_item(conn, lookup_show(conn, values.get('item_id')))


def handle_requirements(conn, values):
    show = identifier(values.get('show'), '展样号')
    lines = text(values.get('seams'), '必展接缝').splitlines()
    pairs = [tuple(part.strip() for part in line.split(',')) for line in lines if line.strip()]
    install_show_requirements(conn, show, pairs)
    return render_intake_page(conn, show)


def handle_received_lookup(conn, values):
    received = read_received_receipt(conn, identifier(values.get('receipt_id'), '原执号'))
    row = received.receipt
    body = (f'<p>展样 {html(row.show)} · 办理 {html(row.operation)} · 实际缝面 {face_label(row.face)}</p>'
            f'<p>片对 {html(row.left)}–{html(row.right)} · 片修订 {row.left_revision}、{row.right_revision}</p>'
            f'<p>原单 {link(row.ticket_id, url("/ticket", ticket_id=row.ticket_id))} · 发行 {html(row.issuance)}</p>')
    return Page(f'已收原执 {row.receipt_id}', body, received.data())
