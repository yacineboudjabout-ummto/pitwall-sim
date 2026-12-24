"""The command line, where no other test covers it."""

import socket

from typer.testing import CliRunner

from pitwall.cli import app


def test_a_taken_port_is_explained_before_anything_starts() -> None:
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]
        result = CliRunner().invoke(app, ["serve", "--port", str(port)])
    assert result.exit_code == 1
    assert f"http://localhost:{port}" in result.output
    assert "--port" in result.output
