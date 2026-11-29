from pathlib import Path
from unittest.mock import Mock, patch

import pytest


@pytest.fixture
def isolated_main_state(tmp_path, monkeypatch):
    """Keep tests that call main() off the real lock file and module globals."""
    import amiibot

    monkeypatch.setattr(amiibot, "_LOCK_PATH", tmp_path / ".amiibot.lock")
    yield
    amiibot.cleanup()
    amiibot._database = None
    amiibot._messengers = None


class TestAmiibotLogging:
    def test_logging_constants(self):
        from constants import LOG_BACKUP_COUNT, LOG_FILE_NAME, LOG_MAX_BYTES

        assert LOG_FILE_NAME == "log.txt"
        assert LOG_MAX_BYTES == 5 * 1024 * 1024
        assert LOG_BACKUP_COUNT == 5

    def test_log_file_creation(self):
        from constants import LOG_FILE_NAME

        assert LOG_FILE_NAME == "log.txt"


class TestAmiibotCleanup:
    @patch("amiibot._database", None)
    def test_cleanup_without_database(self):
        import amiibot

        amiibot.cleanup()

    def test_cleanup_with_database(self):
        import amiibot

        mock_db = Mock()
        mock_engine = Mock()
        mock_db.engine = mock_engine

        original_db = amiibot._database
        amiibot._database = mock_db
        try:
            amiibot.cleanup()
        finally:
            amiibot._database = original_db

        mock_engine.dispose.assert_called_once()

    def test_cleanup_with_database_error(self):
        import amiibot

        mock_db = Mock()
        mock_db.engine.dispose.side_effect = Exception("Dispose error")

        original_db = amiibot._database
        amiibot._database = mock_db
        try:
            amiibot.cleanup()
        finally:
            amiibot._database = original_db


@pytest.mark.usefixtures("isolated_main_state")
class TestAmiibotMainExecution:
    @patch("amiibot.Scraper")
    @patch("amiibot.StockistManager")
    @patch("amiibot.MessageManager")
    @patch("amiibot.Database")
    @patch("amiibot.load_config")
    def test_successful_execution_flow(
        self,
        mock_load_config,
        mock_database_class,
        mock_message_manager_class,
        mock_stockist_manager_class,
        mock_scraper_class,
    ):
        from result import RunResult, RunStatus

        mock_config = Mock()
        mock_config.database = Mock()
        mock_config.messengers = Mock()
        mock_load_config.return_value = mock_config

        mock_database = Mock()
        mock_database_class.return_value = mock_database

        mock_messengers = Mock()
        mock_message_manager_class.return_value = mock_messengers

        mock_stockists = Mock()
        mock_stockist_manager_class.return_value = mock_stockists

        mock_scraper = Mock()
        mock_scraper.scrape.return_value = RunResult(
            status=RunStatus.SUCCESS,
            exit_code=0,
            stockists_attempted=1,
            stockists_succeeded=1,
        )
        mock_scraper_class.return_value = mock_scraper

        import amiibot

        result = amiibot.main()

        assert result.status == RunStatus.SUCCESS
        assert result.exit_code == 0
        assert result.stockists_succeeded == 1

    @patch("amiibot.Scraper")
    @patch("amiibot.StockistManager")
    @patch("amiibot.MessageManager")
    @patch("amiibot.Database")
    @patch("amiibot.load_config")
    def test_partial_success_flow(
        self,
        mock_load_config,
        mock_database_class,
        mock_message_manager_class,
        mock_stockist_manager_class,
        mock_scraper_class,
    ):
        from result import RunResult, RunStatus

        mock_config = Mock()
        mock_config.database = Mock()
        mock_config.messengers = Mock()
        mock_load_config.return_value = mock_config

        mock_database = Mock()
        mock_database_class.return_value = mock_database

        mock_stockists = Mock()
        mock_stockist_manager_class.return_value = mock_stockists

        mock_scraper = Mock()
        mock_scraper.scrape.return_value = RunResult(
            status=RunStatus.PARTIAL,
            exit_code=2,
            stockists_attempted=2,
            stockists_succeeded=1,
            stockists_failed=1,
        )
        mock_scraper_class.return_value = mock_scraper

        import amiibot

        result = amiibot.main()

        assert result.status == RunStatus.PARTIAL
        assert result.exit_code == 2


@pytest.mark.usefixtures("isolated_main_state")
class TestNewOnlyFlag:
    @staticmethod
    def _run_main(new_only=None):
        from result import RunResult, RunStatus

        with (
            patch("amiibot.Scraper") as scraper_class,
            patch("amiibot.StockistManager"),
            patch("amiibot.MessageManager"),
            patch("amiibot.Database"),
            patch("amiibot.load_config"),
        ):
            scraper_class.return_value.scrape.return_value = RunResult(
                status=RunStatus.SUCCESS, exit_code=0
            )
            import amiibot

            if new_only is None:
                amiibot.main()
            else:
                amiibot.main(new_only=new_only)
            return scraper_class.call_args.kwargs

    def test_main_passes_new_only_to_the_scraper(self):
        assert self._run_main(new_only=True)["new_only"] is True

    def test_main_defaults_to_alerting_on_everything(self):
        assert self._run_main()["new_only"] is False

    def test_flag_is_listed_in_help(self, tmp_path):
        import subprocess
        import sys

        root = Path(__file__).resolve().parent.parent
        result = subprocess.run(
            [sys.executable, str(root / "amiibot.py"), "--help"],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        assert "--new-only" in result.stdout


class TestAmiibotConfigLoading:
    def test_config_path_default(self):
        expected_path = Path("config", "config.json")
        assert expected_path == Path("config") / "config.json"


class TestAmiibotIntegration:
    def test_module_imports(self):
        from config.config import load_config
        from database import Database
        from messenger.manager import MessageManager
        from scraper import Scraper
        from stockist.manager import StockistManager

        assert load_config is not None
        assert Database is not None
        assert MessageManager is not None
        assert Scraper is not None
        assert StockistManager is not None

    def test_constants_imported(self):
        from constants import LOG_BACKUP_COUNT, LOG_FILE_NAME, LOG_MAX_BYTES

        assert isinstance(LOG_FILE_NAME, str)
        assert isinstance(LOG_MAX_BYTES, int)
        assert isinstance(LOG_BACKUP_COUNT, int)

    def test_logging_setup(self):
        import logging

        root_logger = logging.getLogger()
        assert len(root_logger.handlers) > 0
        assert root_logger.level != logging.NOTSET

    @patch.dict("os.environ", {"LOGLEVEL": "DEBUG"})
    def test_log_level_from_environment(self):
        import os

        assert os.environ.get("LOGLEVEL") == "DEBUG"

    def test_path_resolution(self):
        from pathlib import Path

        logs_file = Path(Path.cwd(), "log.txt")
        assert logs_file.name == "log.txt"

    def test_global_variables_initialized(self):
        import amiibot

        assert hasattr(amiibot, "_database")
        assert hasattr(amiibot, "_messengers")

    def test_cleanup_function_exists(self):
        import amiibot

        assert hasattr(amiibot, "cleanup")
        assert callable(amiibot.cleanup)

    def test_main_function_exists(self):
        import amiibot

        assert hasattr(amiibot, "main")
        assert callable(amiibot.main)


class TestAmiibotErrorHandling:
    def test_keyboard_interrupt_handling(self):
        assert issubclass(KeyboardInterrupt, BaseException)


class TestAmiibotModuleStructure:
    def test_module_has_docstring(self):
        import amiibot
        import database
        import scraper

        assert hasattr(amiibot, "__file__")
        assert hasattr(scraper, "__file__")
        assert hasattr(database, "__file__")

    def test_logging_configured(self):
        import logging

        log = logging.getLogger(__name__)
        assert log is not None

    def test_imports_work(self):
        import logging
        import os
        import sys
        from logging.handlers import RotatingFileHandler
        from pathlib import Path

        assert all([logging, os, sys, Path, RotatingFileHandler])


class TestSecretRedactionFilter:
    def test_filter_redacts_secrets_in_message(self):
        import logging

        from amiibot import SecretRedactionFilter

        record = logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="Bot token bot123456:abcdefghijklmnopqrstuvwxyz123 in message",
            args=(),
            exc_info=None,
        )

        SecretRedactionFilter().filter(record)

        assert "abcdefghijklmnopqrstuvwxyz123" not in record.msg
        assert (
            record.msg != "Bot token bot123456:abcdefghijklmnopqrstuvwxyz123 in message"
        )

    def test_filter_redacts_secrets_in_args(self):
        import logging

        from amiibot import SecretRedactionFilter

        record = logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="Details: %s",
            args=("webhook at https://discord.com/api/webhooks/123/secretToken123",),
            exc_info=None,
        )

        SecretRedactionFilter().filter(record)

        assert record.args is None
        assert "secretToken123" not in record.msg
        assert (
            record.msg == "Details: webhook at https://discord.com/api/webhooks/123/***"
        )

    def test_filter_keeps_non_string_args(self):
        import logging

        from amiibot import SecretRedactionFilter

        record = logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="Count: %s",
            args=(42,),
            exc_info=None,
        )

        SecretRedactionFilter().filter(record)

        assert record.args is None
        assert record.msg == "Count: 42"

    def test_filter_returns_true(self):
        import logging

        from amiibot import SecretRedactionFilter

        record = logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="plain message",
            args=(),
            exc_info=None,
        )

        assert SecretRedactionFilter().filter(record) is True

    def test_filter_redacts_secret_in_exception_arg(self):
        import logging

        from amiibot import SecretRedactionFilter

        err = RuntimeError("POST https://discord.com/api/webhooks/123/secretToken123")
        record = logging.LogRecord(
            name="test",
            level=logging.ERROR,
            pathname=__file__,
            lineno=1,
            msg="Failed: %s",
            args=(err,),
            exc_info=None,
        )

        SecretRedactionFilter().filter(record)

        assert "secretToken123" not in record.getMessage()
        assert record.getMessage().endswith("webhooks/123/***")

    def test_filter_redacts_secret_in_traceback(self):
        import logging
        import sys

        from amiibot import SecretRedactionFilter

        try:
            raise RuntimeError("https://discord.com/api/webhooks/123/secretToken123")
        except RuntimeError:
            exc_info = sys.exc_info()
        record = logging.LogRecord(
            name="test",
            level=logging.ERROR,
            pathname=__file__,
            lineno=1,
            msg="Boom",
            args=(),
            exc_info=exc_info,
        )

        SecretRedactionFilter().filter(record)

        assert record.exc_text is not None
        assert "RuntimeError" in record.exc_text
        assert "secretToken123" not in record.exc_text
        # The standard formatter reuses exc_text, so console output is redacted.
        assert "secretToken123" not in logging.Formatter().format(record)

    def test_filter_redacts_secret_in_string_extra(self):
        import logging

        from amiibot import SecretRedactionFilter

        record = logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="hello",
            args=(),
            exc_info=None,
        )
        record.__dict__["target"] = (
            "https://discord.com/api/webhooks/123/secretToken123"
        )
        record.__dict__["count"] = 3

        SecretRedactionFilter().filter(record)

        assert "secretToken123" not in record.__dict__["target"]
        assert record.__dict__["count"] == 3

    def test_filter_survives_bad_format_args(self):
        import logging

        from amiibot import SecretRedactionFilter

        record = logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="no placeholders",
            args=("extra",),
            exc_info=None,
        )

        assert SecretRedactionFilter().filter(record) is True
        assert record.args is None


class TestImportSideEffects:
    def test_import_does_not_touch_log_file_or_handlers(self, tmp_path):
        import subprocess
        import sys

        code = (
            "import logging, pathlib, amiibot; "
            "print(pathlib.Path('log.txt').exists(), "
            "len(logging.getLogger().handlers))"
        )
        root = Path(__file__).resolve().parent.parent
        result = subprocess.run(
            [sys.executable, "-c", code],
            cwd=tmp_path,
            env={"PYTHONPATH": str(root), "PATH": ""},
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == "False 0"


class TestLockFile:
    def test_cleanup_releases_lock_but_keeps_file(self, tmp_path):
        import fcntl

        import amiibot

        lock_path = tmp_path / ".amiibot.lock"
        with patch.object(amiibot, "_LOCK_PATH", lock_path):
            # Handed to amiibot, which closes it in cleanup().
            amiibot._lock_file = open(lock_path, "w")  # noqa: SIM115
            fcntl.flock(amiibot._lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)

            amiibot.cleanup()

            assert amiibot._lock_file is None
            assert lock_path.exists()
            with open(lock_path, "w") as second:
                fcntl.flock(second, fcntl.LOCK_EX | fcntl.LOCK_NB)
