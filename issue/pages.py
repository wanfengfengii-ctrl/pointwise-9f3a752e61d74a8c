import argparse
from pathlib import Path

from exhibit.pages import (handle_lookup, handle_receive, handle_received_lookup, handle_release,
                           handle_requirements, initialize_exhibit, render_intake_page)
from exhibit.requirements import install_show_requirements
from issue.ledger import init_issue_ledger, list_issuances
from issue.review import ReviewConfirmation, make_review_confirmation
from issue.tickets import download_ticket, issue_ticket
from measure.observations import init_observations, record_observation
from measure.orientation import face_label
from measure.pages import handle_observe, handle_preview, render_measure_page
from pieces.catalog import PieceRef, init_piece_catalog, list_shows, register_piece
from pieces.faces import validate_faces
from pieces.pages import handle_register, render_piece_form, render_piece_page
from rework.groups import init_rework_groups
from rework.intake import init_rework_intake
from rework.pages import (handle_open, handle_package_download, handle_receive as handle_seal_receive,
                          handle_release as handle_seal_release, handle_show as handle_seal_show,
                          render_rework_page, render_teacher_group_page)
from workbench import (Download, Page, Problem, atomic, create_server, database, form, hidden, html,
                       identifier, input_field, json_object, link, section, serve, url)


WORKDAY = Path(__file__).resolve().parents[1] / 'samples' / 'workday.json'


def render_issue_confirmation(proof):
    confirmation = make_review_confirmation(proof)
    controls = ''.join(hidden(key, value) for key, value in confirmation.fields().items())
    return section('冻结发行', form('/issue', controls, '确认所见并发行'))


def handle_issue_ticket(conn, values):
    ticket = issue_ticket(conn, ReviewConfirmation.from_form(values))
    download = link('下载原试缝单', url('/ticket', ticket_id=ticket.ticket_id))
    history = link('试缝单历史', url('/tickets', show=ticket.show))
    body = (f'<p>发行 {html(ticket.issuance)} · {html(ticket.left.piece_id)}–{html(ticket.right.piece_id)} '
            f'· {face_label(ticket.face)}</p><p>{download} · {history}</p>')
    return Page(f'原单 {ticket.ticket_id} 已发行', body, ticket.data(), 201)


def handle_ticket_download(conn, values):
    ticket_id = values.get('ticket_id')
    return Download(f'{ticket_id}.json', download_ticket(conn, ticket_id))


def _install_workday(conn):
    data = json_object(WORKDAY.read_bytes())
    seed = identifier(data['seed'], '工作样例标记')
    known = conn.execute('SELECT 1 FROM initialized_workdays WHERE seed = ?', (seed,)).fetchone()
    if known:
        return
    show = identifier(data['show'], '展样号')
    if show in list_shows(conn):
        raise Problem(409, '样例展样号已用于人工登记')
    for row in data['pieces']:
        register_piece(conn, PieceRef(show, row['piece_id']), validate_faces(row['front'], row['back']), row['pattern'])
    for row in data['observations']:
        record_observation(conn, show, row['number'], PieceRef(show, row['left']), PieceRef(show, row['right']), row['face'])
    install_show_requirements(conn, show, data['required_seams'])
    conn.execute('INSERT INTO initialized_workdays(seed) VALUES (?)', (seed,))


def initialize_teacher(path, *, seed=False):
    with database(path) as conn, atomic(conn):
        init_piece_catalog(conn)
        init_observations(conn)
        init_issue_ledger(conn)
        initialize_exhibit(conn)
        init_rework_groups(conn)
        init_rework_intake(conn)
        conn.execute('CREATE TABLE IF NOT EXISTS initialized_workdays(seed TEXT PRIMARY KEY)')
        if seed:
            _install_workday(conn)


def _home(conn):
    shows = list_shows(conn)
    show_links = []
    for show in shows:
        navigation = ' · '.join((link('原片', url('/pieces', show=show)), link('量测与选缝', url('/measure', show=show)),
                                 link('试缝单', url('/tickets', show=show)), link('点收与交展', url('/exhibit', show=show)),
                                 link('返缝交展', url('/rework', show=show))))
        show_links.append(f'<li><strong>{html(show)}</strong> {navigation}</li>')
    listing = f'<ul>{"".join(show_links)}</ul>' if show_links else '<p>先登记展样的第一片布</p>'
    return Page('教师校缝台', section('展样', listing) + section('登记原片', render_piece_form())
                + section('布展查件', form('/show', input_field('item_id', '展件号'), '查展件', method='get')),
                {'shows': shows})


def _ticket_history(conn, show):
    tickets = list_issuances(conn, show)
    rows = []
    for ticket in tickets:
        original = link(ticket.ticket_id, url('/ticket', ticket_id=ticket.ticket_id))
        evidence = '、'.join(row.number for row in ticket.evidence)
        rows.append(f'<li>{original} · {html(ticket.left.piece_id)}–{html(ticket.right.piece_id)} '
                    f'· {face_label(ticket.face)} · 校样 {ticket.measure_revision} · {html(evidence)}</li>')
    listing = f'<ol>{"".join(rows)}</ol>' if rows else '<p>尚无试缝原单</p>'
    return Page('冻结试缝单历史', listing + f'<p>{link("回到选缝", url("/measure", show=show))}</p>',
                {'show': show, 'tickets': [ticket.data() for ticket in tickets]})


def _dispatch(conn, request):
    route = request.method, request.path
    values = request.values
    if route == ('GET', '/'):
        return _home(conn)
    show_pages = {'/pieces': render_piece_page, '/measure': render_measure_page,
                  '/tickets': _ticket_history, '/exhibit': render_intake_page, '/rework': render_rework_page}
    if request.method == 'GET' and request.path in show_pages:
        return show_pages[request.path](conn, identifier(values.get('show'), '展样号'))
    if route == ('GET', '/preview'):
        return handle_preview(conn, values, render_issue_confirmation)
    if route == ('POST', '/receive'):
        return handle_receive(conn, request)
    if route == ('POST', '/rework/receive'):
        return handle_seal_receive(conn, request)
    handlers = {('POST', '/pieces'): handle_register, ('POST', '/measure'): handle_observe,
                ('POST', '/issue'): handle_issue_ticket, ('GET', '/ticket'): handle_ticket_download,
                ('POST', '/requirements'): handle_requirements, ('POST', '/release'): handle_release,
                ('GET', '/show'): handle_lookup, ('GET', '/received'): handle_received_lookup,
                ('POST', '/rework/open'): handle_open, ('GET', '/rework/package'): handle_package_download,
                ('GET', '/rework/group'): lambda conn, values: render_teacher_group_page(conn, values.get('group_id')),
                ('POST', '/rework/release'): handle_seal_release, ('GET', '/rework/show'): handle_seal_show}
    handler = handlers.get(route)
    if handler is None:
        raise Problem(404, '未知教师台入口')
    return handler(conn, values)


def create_teacher_server(path, port=0, *, seed=False):
    initialize_teacher(path, seed=seed)
    return create_server('拼布展 · 教师台', lambda: database(path), _dispatch, port)


def main():
    parser = argparse.ArgumentParser(description='社区拼布展教师台')
    parser.add_argument('--db', required=True, help='教师库路径')
    parser.add_argument('--port', type=int, default=8061)
    parser.add_argument('--seed', action='store_true', help='安装一次工作日样例')
    parser.add_argument('--init-only', action='store_true', help='初始化后退出')
    args = parser.parse_args()
    if args.init_only:
        initialize_teacher(args.db, seed=args.seed)
    else:
        serve(create_teacher_server(args.db, args.port, seed=args.seed))


if __name__ == '__main__':
    main()
