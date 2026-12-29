"""Tests of what the `exocampus` command does before any subcommand."""

from conftest import Host


def test_help_describes_the_tool(host: Host) -> None:
    result = host.run("--help")

    assert result.returncode == 0
    assert "Extract claims from sources" in result.stdout
    assert result.stderr == ""
