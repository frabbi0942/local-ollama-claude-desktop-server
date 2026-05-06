from click.testing import CliRunner

from cdo.cli import main


def test_cdo_help_lists_commands():
    runner = CliRunner()
    result = runner.invoke(main, ["--help"])
    assert result.exit_code == 0
    assert "serve" in result.output
    assert "doctor" in result.output


def test_cdo_version_prints_version():
    from cdo import __version__
    runner = CliRunner()
    result = runner.invoke(main, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_cdo_unknown_command_returns_nonzero():
    runner = CliRunner()
    result = runner.invoke(main, ["nonsense-command"])
    assert result.exit_code != 0
