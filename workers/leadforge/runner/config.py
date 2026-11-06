import os
import socket
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    database_url: str
    worker_id: str
    lease_seconds: int
    idle_sleep: float

    @classmethod
    def from_env(cls) -> "Config":
        return cls(
            database_url=os.environ.get("DATABASE_URL", "postgresql://leadforge:leadforge_dev@127.0.0.1:5433/leadforge"),
            worker_id=os.environ.get("WORKER_ID") or f"{socket.gethostname()}-{os.getpid()}",
            lease_seconds=int(os.environ.get("LEASE_SECONDS", "180")),  # Maps/crawl jobs can take > 60 s
            idle_sleep=float(os.environ.get("IDLE_SLEEP", "1")),
        )
