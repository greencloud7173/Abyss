import datetime
import os
from pathlib import Path

class Logger:
    def __init__(self, level="debug"):
        timestamp = datetime.datetime.now().strftime("%Y%m%d%H%M%S%f")
        repo_root = Path(__file__).resolve().parents[2]
        log_dir = Path(os.environ.get(
            "ABYSS_TEST_LOG_DIR", repo_root / "cmake-build-abyss/test/logs"))
        log_dir.mkdir(parents=True, exist_ok=True)
        self.filename = log_dir / f"log_{timestamp}_{os.getpid()}.txt"
        self.level = level

    def debug(self, *messages):
        if self.level == "debug":
            self.info(*messages)

    def info(self, *messages):
        full_message = ' '.join(str(message) for message in messages)
        with self.filename.open("a") as log_file:
            log_file.write(full_message + "\n")

logger = Logger(level="debug")
