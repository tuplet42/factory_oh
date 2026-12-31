import os
from pathlib import Path
import tempfile
import time

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "runtime" / "latest.jpg"


class FrameBuffer:
    def __init__(self, path=DEFAULT_PATH):
        self.path = Path(path).expanduser().resolve()

    def publish(self, jpeg: bytes) -> None:
        if not (jpeg.startswith(b"\xff\xd8") and jpeg.endswith(b"\xff\xd9")):
            raise ValueError("Expected JPEG bytes")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(
                dir=self.path.parent, prefix=".frame-", delete=False
            ) as temp:
                temp_path = Path(temp.name)
                temp.write(jpeg)
            # Same filesystem: readers see the old or new complete JPEG.
            os.replace(temp_path, self.path)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)

    def read_jpeg(self, max_age: float = 3.0) -> bytes:
        """Return a fresh frame; raise if missing or stale.

        Age measures local publication time, not camera sensor time.
        """
        if max_age <= 0:
            raise ValueError("max_age must be positive")
        with self.path.open("rb") as frame:
            age = time.time() - os.fstat(frame.fileno()).st_mtime
            if age < 0 or age > max_age:
                raise TimeoutError(f"Frame is stale (age={age:.2f}s)")
            return frame.read()