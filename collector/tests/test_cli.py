import logging
import tempfile
from pathlib import Path
from unittest import TestCase

from collector.__main__ import configure_logging


class LogFileTests(TestCase):
    def tearDown(self):
        root = logging.getLogger()
        for handler in root.handlers[:]:
            handler.close()
            root.removeHandler(handler)

    def test_log_file_is_created_with_parent_directory(self):
        """Opcja pliku logu tworzy brakujący katalog i zapisuje komunikaty w formacie czytanym przez stronę WWW."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "logs" / "collector.log"
            configure_logging(str(path))
            logging.getLogger("collector").info("AAPL: zapisano")
            self.tearDown()
            self.assertRegex(path.read_text(encoding="utf-8"), r"^\S+ \S+ INFO collector: AAPL: zapisano$")
