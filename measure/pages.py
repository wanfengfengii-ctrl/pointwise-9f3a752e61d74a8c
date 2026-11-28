from dataclasses import asdict

from measure.observations import record_observation, read_revision_observations
from measure.orientation import FACE_CHOICES, face_label
from measure.proofs import preview_seam
from measure.revisions import current_measure_revision
from pieces.catalog import PieceRef, list_show_pieces
from pieces.pages import render_piece_card, render_piece_choices
from workbench import Page, form, hidden, html, identifier, input_field, link, positive, section, select, url


def render_observation_form(show, pieces):
    controls = (hidden('show', show) + input_field('number', '纸质量测原号')
                + render_piece_choices(pieces, 'left', '起始片') + render_piece_choices(pieces, 'right', '结束片')
                + select('face', '相对朝向', FACE_CHOICES))
    return form('/measure', controls, '登记量测')


def render_evidence(observations):
    items = ''.join(f'<li>{html(row.number)} · {html(row.left)}–{html(row.right)} · {face_label(row.face)}</li>'
                    for row in observations)
    return f'<ol>{items}</ol>' if items else '<p>无相连量测</p>'


def render_preview(proof, confirmation=''):
    result = {'missing': '欠据', 'conflict': '矛盾'}
    caption = face_label(proof.face) if proof.face is not None else result[proof.result.status]
    version = proof.measure_revision if proof.measure_revision is not None else '未登记'
    prepared = (f'<p>校样修订 {html(version)} · 缝面 <strong>{html(caption)}</strong></p>'
                + render_evidence(proof.evidence))
    cards = render_piece_card(proof.left) + render_piece_card(proof.right)
    back = link('回到量测与选缝', url('/measure', show=proof.show))
    return (section('缝面及量测出处', prepared) + section('所见布片', f'<div class="pieces">{cards}</div>')
            + confirmation + f'<p>{back}</p>')


def handle_observe(conn, values):
    show = identifier(values.get('show'), '展样号')
    observation, revision = record_observation(conn, show, values.get('number'),
                                              PieceRef.parse(values.get('left')),
                                              PieceRef.parse(values.get('right')), values.get('face'))
    back = link('继续量测或选缝', url('/measure', show=show))
    body = f'<p>工作校样修订 {revision.revision}</p>{render_evidence((observation,))}<p>{back}</p>'
    return Page('已登记原量测', body, {'observation': asdict(observation), 'revision': asdict(revision)}, 201)


def handle_preview(conn, values, render_confirmation):
    raw_revision = values.get('revision')
    revision = positive(raw_revision, '校样修订') if raw_revision is not None else None
    proof = preview_seam(conn, identifier(values.get('show'), '展样号'),
                         PieceRef.parse(values.get('left')), PieceRef.parse(values.get('right')), revision)
    confirmation = render_confirmation(proof) if proof.face is not None else ''
    return Page('缝面校样', render_preview(proof, confirmation), proof.data())


def render_measure_page(conn, show):
    pieces = list_show_pieces(conn, show)
    revision = current_measure_revision(conn, show)
    observations = read_revision_observations(conn, revision) if revision else ()
    number = revision.revision if revision else None
    if len(pieces) < 2:
        forms = f'<p>{link("先登记至少两片", url("/pieces", show=show))}</p>'
    else:
        controls = (hidden('show', show) + render_piece_choices(pieces, 'left', '起始片')
                    + render_piece_choices(pieces, 'right', '结束片'))
        forms = (section('查看校样', form('/preview', controls, '预览缝面', method='get'))
                 + section('录入纸质量测', render_observation_form(show, pieces)))
    links = link('试缝单历史', url('/tickets', show=show)) + ' · ' + link('点收与交展', url('/exhibit', show=show))
    body = forms + section('工作校样' if number is None else f'工作校样 {number}', render_evidence(observations))
    data = {'show': show, 'revision': number, 'observations': [asdict(row) for row in observations]}
    return Page('量测与选缝', f'<nav>{links}</nav>' + body, data)
