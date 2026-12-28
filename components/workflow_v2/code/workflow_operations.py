"""Durable operation ownership and call slots, separate from response storage."""
from contextlib import contextmanager, ExitStack
from pathlib import Path
import errno
import os

from global_k54.common import digest, exact, read, require, save


@contextmanager
def operation_lock(output):
    """Cover lookup and publication, including offline repair. Never acquire recursively."""
    from steerdec.v3_journal import writer_lock
    output = Path(output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        try:
            stack.enter_context(writer_lock(output.with_name(output.name + '.operation')))
        except OSError as exc:
            if exc.errno not in (errno.EAGAIN, errno.EACCES, errno.EDEADLK):
                raise
            raise ValueError('OPERATION_IN_PROGRESS: ' + str(output)) from exc
        yield


def sync_directory(path):
    if os.name == 'posix':
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


class CallLedger:
    """One writer holds the operation lock or owns a fresh Maker namespace.

    Losing the ledger, a reserved directory or its intent never reopens a slot.
    A write interrupted before the replace cannot have reached generation.
    """
    filename = 'CALL_RESERVATIONS.json'

    @classmethod
    def initial(cls, root, submission):
        return dict(schema='steerdec-call-reservations-v1', root=str(Path(root).resolve()),
                    operation_sha256=digest(submission), slots={})

    def __init__(self, root, submission, *, create=False):
        self.root = Path(root).resolve()
        self.path = self.root/self.filename
        header = self.initial(self.root, submission)
        require(not self.path.is_symlink(), 'RESERVATION_NAMESPACE_CHANGED')
        if create:
            exact(self.path, header)
            sync_directory(self.root)
        require(self.path.is_file(), 'UNKNOWN_NOT_REISSUED: missing operation reservations')
        self.value = read(self.path)
        self.slots = self.value['slots']
        require(isinstance(self.slots, dict) and self.value == dict(header, slots=self.slots),
                'RESERVATION_OPERATION_CHANGED')
        for key in self.slots:
            require(self.key(self.root/key) == key, 'RESERVATION_NAMESPACE_CHANGED')

    def key(self, directory):
        directory = Path(directory)
        require(directory.absolute() == directory.resolve(), 'AMBIGUOUS_CALL_NAMESPACE')
        return directory.resolve().relative_to(self.root).as_posix()

    def reserve(self, directory, intent):
        key = self.key(directory)
        require(key not in self.slots and self.value == read(self.path),
                'UNKNOWN_NOT_REISSUED: conflicting reservation ' + key)
        self.slots[key] = digest(intent)
        save(self.path, self.value)
        sync_directory(self.root)

    def verify(self, directory, intent):
        key = self.key(directory)
        require(self.slots.get(key) == digest(intent), 'CALL_RESERVATION_MISMATCH: ' + key)

    def reconcile(self, directories, *, under=None):
        expected = {self.key(d) for d in directories}
        prefix = self.key(under) + '/' if under is not None else ''
        require(expected == {key for key in self.slots if key.startswith(prefix)}
                and self.value == read(self.path), 'UNKNOWN_NOT_REISSUED: operation slots changed')
        for directory in directories:
            self.verify(directory, read(directory/'INTENT.json'))
        return {key: self.slots[key] for key in sorted(expected)}
