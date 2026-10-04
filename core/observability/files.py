"""Private local files with descriptor-relative POSIX publication and kernel locks.

Linux is the supported deployment platform. Windows uses reparse-point rejection
and filesystem replacement; directory fsync and POSIX ACL guarantees are unavailable.
"""

from __future__ import annotations

import os
import stat
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from enum import StrEnum
from pathlib import Path
from typing import BinaryIO
from uuid import uuid4


class FileCode(StrEnum):
    UNSAFE_PATH = "UNSAFE_PATH"
    SIZE_LIMIT = "SIZE_LIMIT"
    WRITE_FAILED = "WRITE_FAILED"
    FILE_FSYNC_FAILED = "FILE_FSYNC_FAILED"
    REPLACE_FAILED = "REPLACE_FAILED"
    DURABILITY_UNCERTAIN = "DURABILITY_UNCERTAIN"
    READ_FAILED = "READ_FAILED"
    LOCK_CONFLICT = "LOCK_CONFLICT"
    INVALID_STATE = "INVALID_STATE"
    SCOPE_MISMATCH = "SCOPE_MISMATCH"
    CAPACITY_EXCEEDED = "CAPACITY_EXCEEDED"


class LocalFileError(Exception):
    def __init__(self, code: FileCode) -> None:
        self.code = code
        self.durability_uncertain = code == FileCode.DURABILITY_UNCERTAIN
        super().__init__(code.value)


def _redirected(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)


class SecureDirectory:
    def __init__(self, path: Path, mode: int) -> None:
        self.path = path.absolute()
        self.mode = mode
        self.fd: int | None = None
        self.identity: tuple[int, int] | None = None

    def __enter__(self) -> SecureDirectory:
        try:
            if ".." in self.path.parts:
                raise LocalFileError(FileCode.UNSAFE_PATH)
            if sys.platform != "win32":
                fd = os.open(self.path.anchor, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    for index, part in enumerate(self.path.parts[1:]):
                        final = index == len(self.path.parts) - 2
                        created = False
                        if final:
                            try:
                                os.mkdir(part, self.mode, dir_fd=fd)
                                created = True
                                os.fsync(fd)
                            except FileExistsError:
                                pass
                        child = os.open(
                            part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd
                        )
                        os.close(fd)
                        fd = child
                        if created:
                            os.fchmod(fd, self.mode)
                        info = os.fstat(fd)
                        # Sticky shared ancestors (e.g. /tmp) are allowed; the opened
                        # private child remains pinned by its directory descriptor.
                        if info.st_mode & 0o022 and not (not final and info.st_mode & stat.S_ISVTX):
                            raise LocalFileError(FileCode.UNSAFE_PATH)
                        if final and (
                            info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != self.mode
                        ):
                            raise LocalFileError(FileCode.UNSAFE_PATH)
                    self.fd = fd
                except BaseException:
                    os.close(fd)
                    raise
            else:
                for parent in reversed((self.path, *self.path.parents)):
                    if parent == self.path and not parent.exists():
                        parent.mkdir(mode=self.mode)
                    info = parent.lstat()
                    if _redirected(info) or not stat.S_ISDIR(info.st_mode):
                        raise LocalFileError(FileCode.UNSAFE_PATH)
            info = self.path.lstat()
            self.identity = (info.st_dev, info.st_ino)
            return self
        except (OSError, LocalFileError):
            self.__exit__(None, None, None)
            raise LocalFileError(FileCode.UNSAFE_PATH) from None

    def __exit__(self, *_args: object) -> None:
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def _path(self, name: str) -> str | Path:
        if not name or Path(name).name != name or name in {".", ".."}:
            raise LocalFileError(FileCode.UNSAFE_PATH)
        # Fail if the path has been redirected even though POSIX operations remain
        # confined to the original opened directory.
        info = self.path.lstat()
        if _redirected(info) or (info.st_dev, info.st_ino) != self.identity:
            raise LocalFileError(FileCode.UNSAFE_PATH)
        return name if self.fd is not None else self.path / name

    def _info(self, name: str, mode: int) -> os.stat_result | None:
        target = self._path(name)
        try:
            info = os.stat(target, dir_fd=self.fd, follow_symlinks=False)
        except FileNotFoundError:
            return None
        if _redirected(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise LocalFileError(FileCode.UNSAFE_PATH)
        if sys.platform != "win32" and (
            info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != mode
        ):
            raise LocalFileError(FileCode.UNSAFE_PATH)
        return info

    def read(self, name: str, limit: int, mode: int) -> bytes | None:
        try:
            info = self._info(name, mode)
            if info is None:
                return None
            if info.st_size > limit:
                raise LocalFileError(FileCode.SIZE_LIMIT)
            fd = os.open(
                self._path(name),
                os.O_RDONLY
                | getattr(os, "O_NOFOLLOW", 0)
                | getattr(os, "O_BINARY", 0)
                | getattr(os, "O_NONBLOCK", 0),
                dir_fd=self.fd,
            )
            with os.fdopen(fd, "rb") as stream:
                opened = os.fstat(stream.fileno())
                if (info.st_dev, info.st_ino) != (opened.st_dev, opened.st_ino):
                    raise LocalFileError(FileCode.UNSAFE_PATH)
                data = stream.read(limit + 1)
            if len(data) > limit:
                raise LocalFileError(FileCode.SIZE_LIMIT)
            return data
        except OSError:
            raise LocalFileError(FileCode.READ_FAILED) from None

    def publish(self, name: str, data: bytes, limit: int, mode: int) -> None:
        if len(data) > limit:
            raise LocalFileError(FileCode.SIZE_LIMIT)
        temporary = ".observer-" + uuid4().hex + ".tmp"
        stage = FileCode.WRITE_FAILED
        created = False
        try:
            self._info(name, mode)
            fd = os.open(
                self._path(temporary),
                os.O_WRONLY
                | os.O_CREAT
                | os.O_EXCL
                | getattr(os, "O_NOFOLLOW", 0)
                | getattr(os, "O_BINARY", 0),
                mode,
                dir_fd=self.fd,
            )
            created = True
            with os.fdopen(fd, "wb", buffering=0) as stream:
                if sys.platform != "win32":
                    os.fchmod(stream.fileno(), mode)
                self._write(stream, data)
                stage = FileCode.FILE_FSYNC_FAILED
                os.fsync(stream.fileno())
            stage = FileCode.REPLACE_FAILED
            self._info(name, mode)
            os.replace(
                self._path(temporary), self._path(name), src_dir_fd=self.fd, dst_dir_fd=self.fd
            )
            created = False
            stage = FileCode.DURABILITY_UNCERTAIN
            if self.fd is not None:
                os.fsync(self.fd)
        except OSError:
            raise LocalFileError(stage) from None
        finally:
            if created:
                try:
                    os.unlink(self._path(temporary), dir_fd=self.fd)
                except OSError:
                    pass

    @staticmethod
    def _write(stream: BinaryIO, data: bytes) -> None:
        view = memoryview(data)
        while view:
            written = stream.write(view)
            if not written:
                raise OSError("WRITE_FAILED")
            view = view[written:]

    @contextmanager
    def lock(self, name: str = "writer.lock") -> Iterator[None]:
        fd: int | None = None
        locked = False
        try:
            prior = self._info(name, 0o600)
            flags = os.O_RDWR | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
            try:
                fd = os.open(
                    self._path(name), flags | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=self.fd
                )
            except FileExistsError:
                prior = self._info(name, 0o600)
                if prior is None:
                    raise LocalFileError(FileCode.UNSAFE_PATH) from None
                fd = os.open(self._path(name), flags, dir_fd=self.fd)
            info = os.fstat(fd)
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_nlink != 1
                or (
                    prior is not None and (info.st_dev, info.st_ino) != (prior.st_dev, prior.st_ino)
                )
            ):
                raise LocalFileError(FileCode.UNSAFE_PATH)
            if sys.platform != "win32":
                import fcntl

                if info.st_uid != os.getuid():
                    raise LocalFileError(FileCode.UNSAFE_PATH)
                os.fchmod(fd, 0o600)
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            else:
                import msvcrt

                if os.fstat(fd).st_size == 0:
                    os.write(fd, b"\0")
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            locked = True
            yield
        except OSError:
            raise LocalFileError(
                FileCode.LOCK_CONFLICT if not locked else FileCode.WRITE_FAILED
            ) from None
        finally:
            # Closing releases either platform's kernel lock, including on crash.
            # Never unlink the lock inode: that could admit a second writer.
            if fd is not None:
                os.close(fd)


def atomic_publish(
    path: Path, data: bytes, *, limit: int, directory_mode: int = 0o750, file_mode: int = 0o640
) -> None:
    with SecureDirectory(path.parent, directory_mode) as directory:
        directory.publish(path.name, data, limit, file_mode)
