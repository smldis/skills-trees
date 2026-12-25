from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from stat import S_ISREG

from .events import LogEvent


@dataclass
class EventRecorder:
    log_file: Path
    _events: list[LogEvent] = field(default_factory=list)
    create_parent: bool = field(default=True, kw_only=True)
    _file_enabled: bool = field(default=True, init=False)

    def __post_init__(self) -> None:
        try:
            if self.create_parent:
                self.log_file.parent.mkdir(parents=True, exist_ok=True)
            if self.log_file.exists():
                info = self.log_file.stat()
                if not S_ISREG(info.st_mode):
                    raise OSError(f"`{self.log_file}` is not a regular file.")
                age = datetime.now(timezone.utc) - datetime.fromtimestamp(info.st_mtime, tz=timezone.utc)
                if age > timedelta(days=2):
                    self.log_file.write_text("", encoding="utf-8")
        except OSError as exc:
            self._disable_file_logging(exc)

    def record(self, event: LogEvent) -> None:
        self._events.append(event)
        if self._file_enabled:
            try:
                with self.log_file.open("a", encoding="utf-8", errors="backslashreplace") as handle:
                    handle.write(f"{event.event_type} {event.message}\n")
            except OSError as exc:
                self._disable_file_logging(exc)

    def events(self) -> list[LogEvent]:
        return list(self._events)

    def _disable_file_logging(self, error: OSError) -> None:
        self._file_enabled = False
        self._events.append(LogEvent("skills.logging.failed", str(error), {"path": str(self.log_file)}))
