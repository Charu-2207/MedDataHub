"""Structured, immutable-raw file storage service with SHA-256 integrity verification."""

import hashlib
import os
import re
import shutil
import stat
from pathlib import Path
from typing import BinaryIO
from uuid import UUID

from app.core.exceptions import IntegrityError, NotFoundError, ResourceLimitError, ValidationError

SAFE_EXT_RE = re.compile(r"^[a-z0-9]{1,10}$")
ALLOWED_MUTABLE_ZONES = {"cache", "processed", "synthetic", "reports", "tmp"}
ALL_ZONES = ALLOWED_MUTABLE_ZONES | {"raw"}


class StorageService:
    """Manages isolated file storage zones and enforces raw upload immutability."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        for zone in ALL_ZONES:
            (self.root / zone).mkdir(parents=True, exist_ok=True)

    @staticmethod
    def compute_sha256(path: Path) -> str:
        """Compute hex SHA-256 digest for a file on disk."""
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(65536), b""):
                digest.update(chunk)
        return digest.hexdigest()

    def resolve_uri(self, relative_uri: str) -> Path:
        """Resolve a stored relative URI and block any path-traversal attempts."""
        candidate = (self.root / relative_uri).resolve()
        if not candidate.is_relative_to(self.root):
            raise ValidationError("Invalid storage path outside configured storage root.")
        return candidate

    def write_raw_once(
        self,
        dataset_id: UUID,
        version_id: UUID,
        extension: str,
        stream: BinaryIO,
        max_bytes: int,
    ) -> tuple[str, str, int]:
        """Stream an upload to tmp/, enforce size limit, hash with SHA-256, and lock in raw/."""
        ext = extension.lower().lstrip(".")
        if not SAFE_EXT_RE.match(ext):
            raise ValidationError("Invalid file extension.", code="invalid_extension")

        target_rel = Path("raw") / str(dataset_id) / f"{version_id}_original.{ext}"
        target_abs = self.resolve_uri(target_rel.as_posix())
        if target_abs.exists():
            raise IntegrityError(
                "Raw artifact already exists and cannot be overwritten.",
                code="raw_immutable_violation",
            )

        tmp_file = self.root / "tmp" / f"{version_id}_{os.getpid()}.part"
        digest = hashlib.sha256()
        total_bytes = 0

        try:
            with tmp_file.open("wb") as out:
                while chunk := stream.read(65536):
                    total_bytes += len(chunk)
                    if total_bytes > max_bytes:
                        raise ResourceLimitError(
                            f"Uploaded file exceeds maximum allowed size ({max_bytes} bytes).",
                            code="upload_size_exceeded",
                        )
                    digest.update(chunk)
                    out.write(chunk)

            if total_bytes == 0:
                raise ValidationError("Uploaded file is empty.", code="empty_file")

            target_abs.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(tmp_file), str(target_abs))
            os.chmod(target_abs, stat.S_IREAD)
        except Exception:
            if tmp_file.exists():
                tmp_file.unlink(missing_ok=True)
            raise

        return target_rel.as_posix(), digest.hexdigest(), total_bytes

    def discard_raw(self, relative_uri: str) -> None:
        """Remove a raw artifact only during failed-upload rollback (never overwrite originals)."""
        candidate = self.resolve_uri(relative_uri)
        raw_root = (self.root / "raw").resolve()
        if not candidate.is_relative_to(raw_root):
            raise ValidationError("Rollback target is not inside the raw storage zone.")
        if candidate.exists():
            os.chmod(candidate, stat.S_IREAD | stat.S_IWRITE)
            candidate.unlink()

    def write_artifact(
        self,
        zone: str,
        dataset_id: UUID,
        filename: str,
        content: bytes,
    ) -> tuple[str, str]:
        """Write derived processed, cached, synthetic, or report artifacts (never raw/)."""
        if zone not in ALLOWED_MUTABLE_ZONES or zone == "tmp":
            raise ValidationError(f"Writing directly to zone '{zone}' is not permitted.")

        safe_name = Path(filename).name
        if safe_name != filename or ".." in safe_name:
            raise ValidationError("Invalid artifact filename.")

        rel_path = Path(zone) / str(dataset_id) / safe_name
        abs_path = self.resolve_uri(rel_path.as_posix())
        abs_path.parent.mkdir(parents=True, exist_ok=True)
        abs_path.write_bytes(content)

        digest = hashlib.sha256(content).hexdigest()
        return rel_path.as_posix(), digest

    def verify_integrity(self, relative_uri: str, expected_sha256: str) -> Path:
        """Verify file exists and matches its stored SHA-256 digest before reading."""
        abs_path = self.resolve_uri(relative_uri)
        if not abs_path.exists():
            raise NotFoundError("Stored dataset artifact is missing.", code="artifact_missing")
        actual = self.compute_sha256(abs_path)
        if actual.lower() != expected_sha256.lower():
            raise IntegrityError(
                "Dataset integrity check failed (SHA-256 mismatch).",
                code="checksum_mismatch",
            )
        return abs_path
