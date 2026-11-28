from dataclasses import asdict

from pieces.catalog import PieceRef, list_show_pieces, register_piece
from pieces.faces import validate_faces
from workbench import Page, form, html, input_field, link, section, select, textarea, url


def render_piece_form(show=''):
    controls = (input_field('show', '展样号', show) + input_field('piece_id', '片号')
                + input_field('front', '正面说明') + input_field('back', '反面说明')
                + textarea('pattern', '图样'))
    return form('/pieces', controls, '登记片修订')


def render_piece_choices(pieces, name, label):
    options = [(f'{piece.show}/{piece.piece_id}',
                f'{piece.piece_id} · 修订 {piece.revision} · {piece.front}') for piece in pieces]
    return select(name, label, options)


def render_piece_card(piece):
    return (f'<article><h3>布片 {html(piece.piece_id)} · 修订 {piece.revision}</h3>'
            f'<p>正面 {html(piece.front)}<br>反面 {html(piece.back)}</p>'
            f'<pre>{html(piece.pattern)}</pre></article>')


def handle_register(conn, values):
    ref = PieceRef(values.get('show'), values.get('piece_id'))
    faces = validate_faces(values.get('front'), values.get('back'))
    piece = register_piece(conn, ref, faces, values.get('pattern'))
    links = link('查看展样原片', url('/pieces', show=ref.show)) + ' ' + link('量测与选缝', url('/measure', show=ref.show))
    return Page('已登记片修订', section('登记结果', render_piece_card(piece) + links), asdict(piece), 201)


def render_piece_page(conn, show):
    pieces = list_show_pieces(conn, show)
    cards = ''.join(render_piece_card(piece) for piece in pieces)
    body = (f'<p>{link("量测与选缝", url("/measure", show=show))} · '
            f'{link("点收与交展", url("/exhibit", show=show))}</p>'
            + section('在册布片', f'<div class="pieces">{cards}</div>' if cards else '<p>尚无布片</p>')
            + section('登记或更新原片', render_piece_form(show)))
    return Page(f'展样 {show} 的原片', body, {'show': show, 'pieces': [asdict(piece) for piece in pieces]})
