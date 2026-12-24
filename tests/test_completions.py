'''
Tests for the "winch completions" command.
'''
from click.testing import CliRunner

from winch.cli import cli


def test_completions_command(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "conf"))
    # A broken config must not stop completions from being generated.
    bad = tmp_path / "bad.toml"
    bad.write_text("not [valid toml")
    log = tmp_path / "winch.log"
    run = CliRunner().invoke

    res = run(cli, ["-c", str(bad), "-l", str(log), "completions", "-s", "bash"])
    assert res.exit_code == 0, res.output
    assert "_WINCH_COMPLETE=bash_complete" in res.output
    assert not log.exists()
    res = run(cli, ["-c", str(tmp_path / "missing.toml"), "completions", "-s", "bash"])
    assert res.exit_code == 0, res.output

    out = tmp_path / "x" / "_winch"
    assert run(cli, ["completions", "-s", "zsh", "-o", str(out)]).exit_code == 0
    assert out.read_text().startswith("#compdef winch")
    res = run(cli, ["completions", "-s", "zsh", "-o", str(out)])
    assert res.exit_code != 0 and "--force" in res.output
    assert run(cli, ["completions", "-s", "zsh", "-o", str(out), "-f"]).exit_code == 0

    res = run(cli, ["completions", "-s", "fish", "-i"])
    path = tmp_path / "conf" / "fish" / "completions" / "winch.fish"
    assert res.exit_code == 0 and res.output.strip() == str(path)
    assert "fish_complete" in path.read_text()

    res = run(cli, ["completions", "-s", "bash", "-i"])
    assert res.output.strip() == str(tmp_path / "data" / "bash-completion" / "completions" / "winch")
    assert run(cli, ["completions", "-s", "zsh", "-i"]).exit_code != 0
    assert run(cli, ["completions", "-s", "bash", "-i", "-o", str(out)]).exit_code != 0


def test_completion_lists_command(monkeypatch):
    monkeypatch.setenv("COMP_WORDS", "winch comp")
    monkeypatch.setenv("COMP_CWORD", "1")
    res = CliRunner().invoke(cli, [], prog_name="winch",
                             env={"_WINCH_COMPLETE": "bash_complete"})
    assert "plain,completions" in res.output
