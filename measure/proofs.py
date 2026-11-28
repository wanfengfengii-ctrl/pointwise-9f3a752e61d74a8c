from dataclasses import asdict, dataclass

from measure.observations import Observation, read_revision_observations, validate_pair
from measure.orientation import FACE_NAMES, OrientationResult, solve_orientation
from measure.revisions import current_measure_revision, read_measure_revision
from pieces.catalog import current_piece_revision
from pieces.revisions import PieceRevision


@dataclass(frozen=True)
class SeamProof:
    show: str
    measure_revision: int | None
    left: PieceRevision
    right: PieceRevision
    result: OrientationResult
    evidence: tuple[Observation, ...]

    @property
    def face(self):
        return FACE_NAMES[self.result.relation] if self.result.relation is not None else None

    def data(self):
        return {'show': self.show, 'measure_revision': self.measure_revision,
                'left': asdict(self.left), 'right': asdict(self.right),
                'status': self.result.status, 'face': self.face,
                'evidence': [asdict(row) for row in self.evidence]}


def preview_seam(conn, show, left, right, revision=None):
    selected = (current_measure_revision(conn, show) if revision is None
                else read_measure_revision(conn, show, revision))
    validate_pair(conn, show, left, right)
    observations = read_revision_observations(conn, selected) if selected else ()
    result = solve_orientation((row.edge() for row in observations), left.piece_id, right.piece_id)
    by_number = {row.number: row for row in observations}
    evidence = tuple(by_number[number] for number in (result.path or result.conflict))
    return SeamProof(show, selected.revision if selected else None, current_piece_revision(conn, left),
                     current_piece_revision(conn, right), result, evidence)
