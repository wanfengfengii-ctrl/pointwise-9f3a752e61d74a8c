from exhibit.requirements import list_required_seams
from issue.ledger import list_issuances
from measure.orientation import face_label
from pieces.pages import render_piece_card
from pieces.revisions import PieceRevision
from rework.groups import list_show_groups, open_group, read_group
from rework.intake import (coverage_for, find_group_item, lookup_item, read_received_seal,
                           release_group, receive_seal)
from rework.packages import UP_CHOICES, encode_group, up_label
from workbench import (Download, Page, Problem, file_field, form, hidden, html, identifier,
                       input_field, link, section, select, text, url)


def render_rework_page(conn, show):
    required = list_required_seams(conn, show)
    tickets = list_issuances(conn, show)
    groups = list_show_groups(conn, show)
    seams = ''.join(f'<li>{html(seam.left)}–{html(seam.right)}</li>' for seam in required)
    worklist = f'<ul>{seams}</ul>' if seams else '<p>尚未固定必展接缝工作单</p>'
    issued = ''.join(f'<li>{link(ticket.ticket_id, url("/ticket", ticket_id=ticket.ticket_id))} · '
                     f'{html(ticket.left.piece_id)}–{html(ticket.right.piece_id)} · {face_label(ticket.face)}</li>'
                     for ticket in tickets)
    controls = (hidden('show', show) + input_field('tickets', '冻结原单号（英文逗号分隔）')
                + input_field('piece_id', '指定朝上面的片') + select('up', '交展朝上面', UP_CHOICES))
    open_form = form('/rework/open', controls, '开返缝组') if required else ''
    listing = ''.join(f'<li>{link(group.group_id, url("/rework/group", group_id=group.group_id))} · '
                      f'指定 {html(group.required.piece_id)} {up_label(group.required.up)}</li>'
                      for group in groups)
    body = (section('固定工作单', worklist)
            + section('已发行原单', f'<ul>{issued}</ul>' if issued else '<p>尚无原单</p>')
            + section('开返缝组', open_form)
            + section('本展样返缝组', f'<ul>{listing}</ul>' if listing else '<p>尚无返缝组</p>'))
    data = {'show': show, 'required': [seam.key for seam in required],
            'tickets': [ticket.data() for ticket in tickets],
            'groups': [group.data() for group in groups]}
    return Page(f'展样 {show} · 返缝交展', body, data)


def handle_open(conn, values):
    show = identifier(values.get('show'), '展样号')
    raw = text(values.get('tickets'), '原单号清单', 2000)
    ticket_ids = [identifier(part.strip(), '原单号') for part in raw.split(',')]
    if len(set(ticket_ids)) != len(ticket_ids):
        raise Problem(400, '原单号清单重复')
    package = open_group(conn, show, ticket_ids, values.get('piece_id'), values.get('up'))
    download = link('下载组件', url('/rework/package', group_id=package.group_id))
    detail = link('查看返缝组', url('/rework/group', group_id=package.group_id))
    tickets = '、'.join(ticket.ticket_id for ticket in package.tickets)
    body = (f'<p>组号 {html(package.group_id)} · 展样 {html(package.show)} · 原单 {html(tickets)}</p>'
            f'<p>指定 {html(package.required.piece_id)} {up_label(package.required.up)}</p>'
            f'<p>{download} · {detail}</p>')
    return Page(f'返缝组 {package.group_id} 已开组', body, package.data(), 201)


def handle_package_download(conn, values):
    package = read_group(conn, values.get('group_id'))
    return Download(f'{package.group_id}.json', encode_group(package))


def _coverage_section(coverage):
    if coverage['missing']:
        missing = '、'.join('–'.join(pair) for pair in coverage['missing'])
        gaps = f'<p role="alert">欠缝 {html(missing)}</p>'
    else:
        gaps = '<p>必展接缝均在件</p>'
    required = coverage['required_face']
    face = (f'<p>指定 {html(required["piece_id"])} 须{up_label(required["up"])} · '
            f'实为{up_label(coverage["actual_up"])}</p>')
    status = '<p><strong>可签展</strong></p>' if coverage['ready'] else '<p role="alert">暂不可签展</p>'
    return gaps + face + status


def render_teacher_group_page(conn, group_id, *, notice='', status=200):
    package = read_group(conn, group_id)
    sealed = read_received_seal(conn, package.group_id)
    item = find_group_item(conn, package.group_id)
    coverage = coverage_for(package, sealed) if sealed else None
    ticket_rows = ''.join(f'<li>{link(ticket.ticket_id, url("/ticket", ticket_id=ticket.ticket_id))} · '
                          f'{html(ticket.left.piece_id)}–{html(ticket.right.piece_id)} · '
                          f'{face_label(ticket.face)} · 发行 {html(ticket.issuance)}</li>'
                          for ticket in package.tickets)
    piece_rows = ''.join(f'<li>{html(piece.piece_id)} · 修订 {piece.revision}</li>'
                         for piece in package.pieces)
    overview = (f'<p>展样 {html(package.show)} · 指定 {html(package.required.piece_id)} '
                f'{up_label(package.required.up)}</p>'
                f'<p>{link("下载组件", url("/rework/package", group_id=package.group_id))} · '
                f'{link("返缝交展", url("/rework", show=package.show))}</p>')
    info = section('开组冻结', overview + f'<p>布片</p><ul>{piece_rows}</ul><p>原单</p><ul>{ticket_rows}</ul>')
    upload = form('/rework/receive', hidden('group_id', package.group_id)
                  + file_field('sealed', '封交件文件'), '点收封交件', upload=True)
    intake = section('点收封交件', notice + upload)
    if sealed is not None:
        ups = '、'.join(f'{piece.piece_id} {up_label(piece.up)}' for piece in sealed.pieces)
        active = '、'.join(f'{row.ticket_id}（{row.operation}）' for row in sealed.active) or '无在件'
        intake += section('已点收封交件', f'<p>封交号 {html(sealed.seal_id)}</p><p>朝向 {html(ups)}</p>'
                                        f'<p>在件 {html(active)}</p>' + _coverage_section(coverage))
        if item is None:
            intake += section('签展', form('/rework/release', hidden('group_id', package.group_id)
                                          + hidden('confirm', '1'), '确认签展'))
    if item is not None:
        info += section('已签展件', f'<p>{link(item.item_id, url("/rework/show", item_id=item.item_id))}</p>')
    data = {'group': package.data(), 'seal': sealed.data() if sealed else None,
            'coverage': coverage, 'item_id': item.item_id if item else None}
    return Page(f'返缝组 {package.group_id}', info + intake, data, status)


def handle_receive(conn, request):
    group_id = identifier(request.values.get('group_id'), '组号')
    package, sealed = receive_seal(conn, group_id, request.file('sealed'))
    notice = f'<p>已点收封交件 {html(sealed.seal_id)}</p>'
    return render_teacher_group_page(conn, package.group_id, notice=notice)


def handle_release(conn, values):
    if values.get('confirm') != '1':
        raise Problem(400, '须确认签展')
    item, created = release_group(conn, values.get('group_id'))
    return render_item_page(conn, item, 201 if created else 200)


def render_item_page(conn, item, status=200):
    data = item.data()
    piece_rows = ''.join(f'<li>{html(piece["piece_id"])} · 修订 {piece["revision"]} · '
                         f'{up_label(piece["up"])}</li>' for piece in data['pieces'])
    required = data['required']
    sections = [section('签展事实', f'<p>展样 {html(data["show"])} · 组号 {html(data["group_id"])} · '
                                  f'封交号 {html(data["seal_id"])}</p>'
                                  f'<p>指定 {html(required["piece_id"])} {up_label(required["up"])}</p>'
                                  f'<p>各片朝向</p><ul>{piece_rows}</ul>')]
    for seam in data['active']:
        evidence = '、'.join(row['number'] for row in seam['evidence'])
        info = (f'<p>原单 {link(seam["ticket_id"], url("/ticket", ticket_id=seam["ticket_id"]))} · '
                f'发行 {html(seam["issuance"])} · 校样 {seam["measure_revision"]} · 量测 {html(evidence)}</p>'
                f'<p>实缝办理 {html(seam["operation"])} · 原执 {html(seam["receipt_id"])} · '
                f'{face_label(seam["face"])}</p>')
        cards = render_piece_card(PieceRevision.from_data(seam['left'])) \
            + render_piece_card(PieceRevision.from_data(seam['right']))
        sections.append(section(f'接缝 {seam["left"]["piece_id"]}–{seam["right"]["piece_id"]}',
                                info + f'<div class="pieces">{cards}</div>'))
    back = link('返回返缝组', url('/rework/group', group_id=data['group_id']))
    return Page(f'返缝展件 {data["item_id"]}', ''.join(sections) + f'<p>{back}</p>', data, status)


def handle_show(conn, values):
    return render_item_page(conn, lookup_item(conn, values.get('item_id')))
