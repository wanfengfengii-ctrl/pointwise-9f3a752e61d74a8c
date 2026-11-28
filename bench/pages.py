import argparse

from bench.loading import load_ticket, read_loaded_ticket
from bench.operations import download_receipt, stitch_once
from bench.store import find_stitch_result, init_bench_store, list_loaded_tickets, open_bench_store
from measure.orientation import FACE_CHOICES, face_label
from measure.pages import render_evidence
from pieces.pages import render_piece_card
from workbench import Download, Page, Problem, create_server, file_field, form, hidden, html, input_field, link, section, select, serve, url


def render_bench_page(conn, ticket=None):
    upload = form('/load', file_field('package', '原试缝单文件'), '装入原单', upload=True)
    loaded = list_loaded_tickets(conn)
    items = ''.join(f'<li>{link(number, url("/ticket", ticket_id=number))}</li>' for number in loaded)
    overview = section('装入试缝单', upload) + section('已装原单', f'<ul>{items}</ul>' if items else '<p>尚无原单</p>')
    if ticket is None:
        return Page('离线试缝桌', overview, {'loaded': loaded})
    ticket_id = ticket.ticket_id
    receipt = find_stitch_result(conn, ticket_id)
    info = (f'<p>展样 {html(ticket.show)} · 发行 {html(ticket.issuance)} · '
            f'校样 {ticket.measure_revision} · 裁定 <strong>{face_label(ticket.face)}</strong></p>')
    cards = render_piece_card(ticket.left) + render_piece_card(ticket.right)
    controls = (hidden('ticket_id', ticket_id) + input_field('operation', '办理号', receipt.operation if receipt else '')
                + select('face', '实际缝面', FACE_CHOICES, receipt.face if receipt else ticket.face))
    result = '<p>待首次实缝</p>'
    if receipt:
        result = (f'<p>已实缝 · {face_label(receipt.face)} · 原执 {html(receipt.receipt_id)}</p>'
                  f'<p>{link("下载实缝原执", url("/receipt", ticket_id=ticket_id))}</p>')
    body = (section('原单与核片', info + f'<div class="pieces">{cards}</div>' + render_evidence(ticket.evidence))
            + section('实缝办理', result + form('/stitch', controls, '重领原执' if receipt else '登记实缝'))
            + overview)
    return Page(f'原单 {ticket_id}', body, {'ticket': ticket.data(), 'receipt': receipt.data() if receipt else None})


def handle_load(conn, request):
    return render_bench_page(conn, load_ticket(conn, request.file('package')))


def handle_stitch_once(conn, values):
    receipt = stitch_once(conn, values.get('ticket_id'), values.get('operation'), values.get('face'))
    return render_bench_page(conn, read_loaded_ticket(conn, receipt.ticket_id))


def handle_receipt_download(conn, values):
    ticket_id = values.get('ticket_id')
    encoded = download_receipt(conn, ticket_id)
    return Download(f'{ticket_id}-receipt.json', encoded)


def _dispatch(conn, request):
    route = request.method, request.path
    if route == ('GET', '/'):
        return render_bench_page(conn)
    if route == ('GET', '/ticket'):
        return render_bench_page(conn, read_loaded_ticket(conn, request.values.get('ticket_id')))
    if route == ('GET', '/receipt'):
        return handle_receipt_download(conn, request.values)
    if route == ('POST', '/load'):
        return handle_load(conn, request)
    if route == ('POST', '/stitch'):
        return handle_stitch_once(conn, request.values)
    raise Problem(404, '未知试缝桌入口')


def create_bench_server(path, port=0):
    with open_bench_store(path) as conn:
        init_bench_store(conn)
    return create_server('拼布展 · 试缝桌', lambda: open_bench_store(path), _dispatch, port)


def main():
    parser = argparse.ArgumentParser(description='离线试缝桌')
    parser.add_argument('--db', required=True, help='独立桌库路径')
    parser.add_argument('--port', type=int, default=8062)
    args = parser.parse_args()
    serve(create_bench_server(args.db, args.port))


if __name__ == '__main__':
    main()
