from mutate4py._measure_record import file_of_test
from mutate4py._importing_tests import ALL
from mutate4py._selection_outcome import Narrowed, Static, Uncovered


def _found(outcome, node_ids, importing_files):
    if outcome == "narrowed":
        return Narrowed(frozenset(node_ids))
    if outcome == "static":
        if importing_files is not None:
            return Static(frozenset(importing_files))
        return Static(frozenset(file_of_test(node_id) for node_id in node_ids) if node_ids else ALL)
    if outcome == "uncovered":
        return Uncovered()
    return outcome


class FakeSelectionSource:
    def __init__(self, outcome, node_ids=(), *, rootdir, importing_files=None):
        self._found = _found(outcome, list(node_ids), importing_files)
        self._node_ids = list(node_ids)
        self.rootdir = rootdir

    def outcome(self, source_path, line):
        return self._found

    def node_ids_in(self, files):
        return sorted(node_id for node_id in self._node_ids if file_of_test(node_id) in files)
