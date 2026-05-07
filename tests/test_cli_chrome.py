"""Tests for `cdo chrome` — side-Chrome launcher with DevTools port."""
from unittest.mock import MagicMock, patch

import httpx
from click.testing import CliRunner

from cdo.cli import main as cli


def test_chrome_command_errors_when_chrome_missing(tmp_path):
    """If /Applications/Google Chrome.app isn't installed, exit 1
    with a hint, don't crash."""
    runner = CliRunner()
    with patch("cdo.cli.Path") as MockPath:
        # Make .exists() False for the chrome_bin path
        chrome_bin_path = MagicMock()
        chrome_bin_path.exists.return_value = False

        def path_factory(arg):
            if "Google Chrome.app" in str(arg):
                return chrome_bin_path
            # Other paths get a real-ish object
            real = MagicMock()
            real.mkdir = MagicMock()
            return real

        MockPath.side_effect = path_factory
        MockPath.home.return_value = tmp_path

        result = runner.invoke(cli, ["chrome"])
    assert result.exit_code == 1
    assert "Chrome not found" in result.output


def test_chrome_command_succeeds_when_devtools_responds(tmp_path):
    """When subprocess.Popen succeeds and httpx.get returns 200,
    the command reports success."""
    runner = CliRunner()

    fake_response = MagicMock(status_code=200)
    fake_response.json.return_value = {"Browser": "Chrome/147.0.7727.138"}

    with patch("subprocess.Popen") as mock_popen, \
         patch("httpx.get", return_value=fake_response), \
         patch("cdo.cli.Path") as MockPath:
        # Stub Path so chrome_bin exists and profile_dir mkdir is a no-op
        chrome_bin_path = MagicMock()
        chrome_bin_path.exists.return_value = True

        profile_path = MagicMock()
        profile_path.mkdir = MagicMock()

        log_path = MagicMock()
        log_path.open = MagicMock(return_value=MagicMock())

        def path_factory(arg):
            s = str(arg)
            if "Google Chrome.app" in s:
                return chrome_bin_path
            if "/tmp/chrome-cdp-" in s:
                return log_path
            return profile_path

        MockPath.side_effect = path_factory
        MockPath.home.return_value = tmp_path

        result = runner.invoke(cli, ["chrome", "--port", "9222"])

    assert result.exit_code == 0, result.output
    assert "Chrome/147" in result.output
    assert "ready on :9222" in result.output
    mock_popen.assert_called_once()
    # Verify the launched argv has the right flags
    argv = mock_popen.call_args[0][0]
    assert "--remote-debugging-port=9222" in argv
    assert any("--user-data-dir=" in a for a in argv)


def test_chrome_command_times_out_with_helpful_message(tmp_path):
    """If httpx.get keeps failing for 10 polls, exit 1 and point at
    the log file."""
    runner = CliRunner()
    with patch("subprocess.Popen"), \
         patch("httpx.get", side_effect=httpx.ConnectError("nope")), \
         patch("time.monotonic", side_effect=[0, 100, 100]), \
         patch("time.sleep"), \
         patch("cdo.cli.Path") as MockPath:
        chrome_bin_path = MagicMock()
        chrome_bin_path.exists.return_value = True
        profile_path = MagicMock()
        log_path = MagicMock()
        log_path.open = MagicMock(return_value=MagicMock())

        def path_factory(arg):
            if "Google Chrome.app" in str(arg):
                return chrome_bin_path
            if "/tmp/" in str(arg):
                return log_path
            return profile_path

        MockPath.side_effect = path_factory
        MockPath.home.return_value = tmp_path

        result = runner.invoke(cli, ["chrome"])
    assert result.exit_code == 1
    assert "did not respond" in result.output
