#!/usr/bin/env python3
"""Keep pinned clipboard originals independently of rolling cliphist history."""

from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys


PIN_ID = re.compile(r"[0-9a-f]{64}\Z")
EXTENSIONS = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif",
              "image/webp": ".webp", "image/bmp": ".bmp", "image/tiff": ".tiff",
              "image/svg+xml": ".svg", "image/avif": ".avif"}


class PinError(Exception):
    pass


def atomic_write(path, data):
    import tempfile
    fd, name = tempfile.mkstemp(prefix=".pin-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(name, 0o600)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def history_digest(identifier):
    """Verify full cliphist output without holding an image in memory."""
    import hashlib
    import selectors
    import time

    digest = hashlib.sha256()
    with subprocess.Popen(["cliphist", "decode"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
        deadline = time.monotonic() + 5
        try:
            process.stdin.write(identifier.encode())
            process.stdin.close()
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or not selector.select(remaining):
                        raise subprocess.TimeoutExpired(process.args, 5)
                    chunk = os.read(process.stdout.fileno(), 65536)
                    if not chunk:
                        break
                    digest.update(chunk)
            if process.wait(timeout=max(0, deadline - time.monotonic())):
                return None
            return digest.hexdigest()
        finally:
            if process.poll() is None:
                process.kill()


class PinStore:
    def __init__(self, root=None):
        self.root = Path(root) if root is not None else Path(os.environ.get("CLIPBOARD_PIN_ROOT", str(Path.home() / "clipboard/pinned")))

    @contextmanager
    def locked(self, write=False):
        if write:
            self.root.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
            self.root.chmod(0o700)
        if not self.root.exists():
            yield False
            return
        with (self.root / ".lock").open("a") as lock:
            os.chmod(self.root / ".lock", 0o600)
            fcntl.flock(lock, fcntl.LOCK_EX if write else fcntl.LOCK_SH)
            yield True

    def load(self, *, include_paths=False):
        path = self.root / "index.json"
        if not path.exists():
            return []
        try:
            index = json.loads(path.read_text())
            items = index["items"]
            if index["version"] != 1 or not isinstance(items, list):
                raise ValueError()
            resolved_root = self.root.resolve()
            for item in items:
                if not isinstance(item, dict) or not PIN_ID.fullmatch(item.get("id", "")):
                    raise ValueError()
                path = self.content_path(item, resolved_root)
                if include_paths:
                    item["path"] = str(path)
            return items
        except (ValueError, KeyError, TypeError) as error:
            raise PinError("The pinned clipboard index is invalid; it has been left untouched.") from error

    def content_path(self, item, resolved_root=None):
        relative = Path(item["file"])
        if relative.is_absolute() or len(relative.parts) != 2 or relative.parts[0] not in ("text", "images", "files"):
            raise PinError("Invalid pinned file path.")
        if not relative.name.startswith(item["id"] + ".") or ".." in relative.parts:
            raise PinError("Invalid pinned file name.")
        path = self.root / relative
        if (resolved_root or self.root.resolve()) not in path.resolve().parents:
            raise PinError("Pinned file points outside the clipboard folder.")
        return path

    def save(self, items):
        atomic_write(self.root / "index.json", (json.dumps({"version": 1, "items": items}, ensure_ascii=False, indent=2) + "\n").encode())

    def list(self):
        with self.locked() as exists:
            if not exists:
                return []
            return self.load(include_paths=True)

    def pin(self, data, source_entry=""):
        return self._stage_pin(lambda stream: stream.write(data), source_entry)

    def pin_history(self, identifier, source_entry):
        if not re.fullmatch(r"[0-9]+", identifier):
            raise PinError("Invalid history item.")

        def decode(stream):
            try:
                subprocess.run(["cliphist", "decode"], input=identifier.encode(), stdout=stream,
                               stderr=subprocess.DEVNULL, timeout=10, check=True)
            except (OSError, subprocess.SubprocessError) as error:
                raise PinError("Could not pin this history item. It may have been removed.") from error

        return self._stage_pin(decode, source_entry)

    def _stage_pin(self, write, source_entry):
        import tempfile

        # Write once on the destination filesystem. Don't block readers during
        # decoding, and never publish incomplete output from a failed decoder.
        with self.locked(write=True):
            fd, name = tempfile.mkstemp(prefix=".pin-", dir=self.root)
        try:
            with os.fdopen(fd, "w+b") as stream:
                write(stream)
                stream.flush()
                os.fsync(stream.fileno())
                stream.seek(0)
                return self._commit_pin(stream, Path(name), source_entry)
        finally:
            Path(name).unlink(missing_ok=True)

    def _commit_pin(self, stream, staged, source_entry):
        import codecs
        import hashlib
        from datetime import datetime, timezone

        try:
            mime = subprocess.run(["file", "--brief", "--mime-type", "-"], stdin=stream,
                                  capture_output=True, timeout=10, check=True).stdout.decode().strip()
        except (OSError, subprocess.SubprocessError, UnicodeError):
            mime = "application/octet-stream"
        stream.seek(0)
        hasher = hashlib.sha256()
        length = 0
        decoder = codecs.getincrementaldecoder("utf-8")()
        text = None if mime.startswith("image/") else ""
        while True:
            chunk = stream.read(128 * 1024)
            hasher.update(chunk)
            length += len(chunk)
            if text is not None:
                if b"\0" in chunk:
                    text = None
                else:
                    try:
                        # Validate the entire stream, retaining only the preview.
                        part = decoder.decode(chunk, final=not chunk)
                        text += part[:300 - len(text)]
                    except UnicodeDecodeError:
                        text = None
            if not chunk:
                break
        digest = hasher.hexdigest()
        if text is not None:
            mime = "text/plain;charset=utf-8"
        category = "images" if mime.startswith("image/") else ("text" if text is not None else "files")
        extension = EXTENSIONS.get(mime, ".txt" if text is not None else ".bin")
        preview = " ".join(text[:300].split())[:120] if text is not None else f"{mime} · {length:,} bytes"
        with self.locked(write=True):
            items = self.load()
            existing = next((item for item in items if item["id"] == digest), None)
            if existing:
                if source_entry and source_entry not in existing["sources"]:
                    existing["sources"] = (existing["sources"] + [source_entry])[-32:]
                # Re-pinning can repair a missing content file without losing the pin.
                os.replace(staged, self.content_path(existing))
            else:
                directory = self.root / category
                directory.mkdir(exist_ok=True, mode=0o700)
                relative = f"{category}/{digest}{extension}"
                os.replace(staged, self.content_path({"id": digest, "file": relative}))
                items.insert(0, {"id": digest, "file": relative, "mime": mime,
                                 "preview": preview or "Empty text", "bytes": length,
                                 "created_at": datetime.now(timezone.utc).isoformat(),
                                 "sources": [source_entry] if source_entry else []})
            self.save(items)
        return digest

    @contextmanager
    def snapshot(self, identifier):
        """Expose only a complete, verified snapshot, even if the original changes."""
        import hashlib

        if not PIN_ID.fullmatch(identifier):
            raise PinError("Invalid pinned item.")
        with os.fdopen(os.memfd_create("clipboard-pin"), "w+b") as payload:
            with self.locked() as exists:
                item = next((item for item in self.load() if item["id"] == identifier), None) if exists else None
                if item is None:
                    raise PinError("This item is no longer pinned.")
                digest = hashlib.sha256()
                try:
                    with self.content_path(item).open("rb") as source:
                        while chunk := source.read(128 * 1024):
                            digest.update(chunk)
                            payload.write(chunk)
                except OSError as error:
                    raise PinError("The pinned file is missing or unreadable.") from error
                if digest.hexdigest() != identifier:
                    raise PinError("The pinned file has changed. Re-pin the original item before pasting.")
            payload.seek(0)
            yield payload, item["mime"]

    def read(self, identifier):
        with self.snapshot(identifier) as (payload, mime):
            return payload.read(), mime

    def unpin(self, identifier):
        if not PIN_ID.fullmatch(identifier):
            raise PinError("Invalid pinned item.")
        with self.locked(write=True):
            items = self.load()
            removed = next((item for item in items if item["id"] == identifier), None)
            self.save([item for item in items if item["id"] != identifier])
            if removed:
                self.content_path(removed).unlink(missing_ok=True)

    def match_history(self, entries, decode=None):
        import hashlib
        with self.locked() as exists:
            items = self.load() if exists else []
        identifiers = {item["id"] for item in items}
        previews = {source.split("\t", 1)[1] for item in items
                    for source in item["sources"] if "\t" in source}
        matches = {}
        for entry in entries:
            identifier, separator, preview = entry.partition("\t")
            if not separator or preview not in previews or not re.fullmatch(r"[0-9]+", identifier):
                continue
            try:
                digest = (hashlib.sha256(decode(identifier)).hexdigest()
                          if decode is not None else history_digest(identifier))
            except (OSError, subprocess.SubprocessError):
                continue  # The rolling history may have removed this item during refresh.
            if digest in identifiers:
                matches[entry] = digest
        return matches


def arguments():
    # These two commands run on picker open and never take an identifier.
    if sys.argv[1:] in (["list"], ["match"]):
        return sys.argv[1], None

    if len(sys.argv) == 3 and sys.argv[1] in ("read", "copy", "copy-for-paste") and PIN_ID.fullmatch(sys.argv[2]):
        return sys.argv[1], sys.argv[2]

    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("list", "pin", "unpin", "read", "copy", "copy-for-paste", "match"))
    parser.add_argument("identifier", nargs="?")
    args = parser.parse_args()
    if args.command not in ("list", "match") and not args.identifier:
        parser.error("This command requires an item ID.")
    return args.command, args.identifier


def main():
    command, identifier = arguments()
    store = PinStore()
    try:
        if command == "match":
            print(json.dumps(store.match_history(sys.stdin.read().splitlines()), ensure_ascii=False))
            return 0
        if command == "pin":
            store.pin_history(identifier, sys.stdin.read())
        elif command == "unpin":
            store.unpin(identifier)
        elif command in ("read", "copy", "copy-for-paste"):
            with store.snapshot(identifier) as (payload, mime):
                if command == "read":
                    import shutil
                    shutil.copyfileobj(payload, sys.stdout.buffer, 128 * 1024)
                elif command == "copy-for-paste":
                    # Keep wl-copy's type detection and the paste helper's timeout.
                    # Replacing this process also avoids passing a second full copy.
                    os.dup2(payload.fileno(), 0)
                    os.execvp("wl-copy", ["wl-copy"])
                else:
                    subprocess.run(["wl-copy", "--type", mime], stdin=payload, check=True,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
            return 0
        print(json.dumps(store.list(), ensure_ascii=False))
    except (PinError, OSError, subprocess.SubprocessError) as error:
        message = str(error) if isinstance(error, PinError) else "Pinned clipboard operation failed."
        if command not in ("read", "copy-for-paste"):
            try:
                subprocess.Popen(["notify-send", "-a", "Clipboard", "Clipboard", message],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                pass
        print(message, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
