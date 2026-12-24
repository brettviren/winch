'''
Tests for what the shell completes from the configuration.
'''
import pytest
from click.shell_completion import ShellComplete

from winch.cli import cli

NEW_CFG = """
[layer.debian]
release = "bookworm"
description = "The\\nbase"
containerfile = "FROM debian:{release}\\n"

[layer.spack]
version = "v1"
image = "myspack:{version}"
body = "RUN spack {version}\\n"

[recipe.full]
description = "All of it"
stack = ["debian", "spack"]
image_tags = ["latest", "full:v1"]

[recipe.part]
stack = ["spack"]

[run.dev]
image = "recipe.full"
"""

OLD_CFG = """
[debian]
release = ["bookworm", "trixie"]
image = "debian:{release}"

[devel]
parent_kind = "debian"
image = "devel-{parent[release]}"
containerfile = "FROM {parent[image]}"
"""


@pytest.fixture
def home(tmp_path, monkeypatch):
    for var in ("WINCH_CONFIG", "WINCH_PATH", "WINCH_PATHS", "XDG_CONFIG_DIR"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def new(home):
    (home / "new.toml").write_text(NEW_CFG)
    return ["-c", str(home / "new.toml")]


@pytest.fixture
def old(home):
    (home / "old.toml").write_text(OLD_CFG)
    return ["-c", str(home / "old.toml")]


def items(*args, incomplete=""):
    return ShellComplete(cli, {}, "winch", "").get_completions(list(args), incomplete)


def values(*args, incomplete=""):
    return [i.value for i in items(*args, incomplete=incomplete)]


def test_names(new):
    for cmd in ("recipe", "list", "render", "dot"):
        assert values(*new, cmd) == ["full", "part"], cmd
    assert values(*new, "recipe", incomplete="f") == ["full"]
    assert [i.help for i in items(*new, "recipe")] == ["All of it", None]
    assert [(i.value, i.help) for i in items(*new, "run")] == [("dev", "recipe.full")]


def test_stack_and_set(new):
    assert values(*new, "recipe", "--stack") == ["debian", "spack"]
    assert [i.help for i in items(*new, "list", "--stack")] == ["The base", None]
    assert values(*new, "recipe", "--stack", incomplete="debian,") == ["debian,spack"]
    assert values(*new, "recipe", "--set") == ["debian.release=", "spack.image=", "spack.version="]
    assert values(*new, "recipe", "--stack", "debian", "--set") == ["debian.release="]
    assert values(*new, "run", "--set", "spack.version=v2", "--set", incomplete="s") == ["spack.image="]


def test_images_and_attributes(new, old):
    found = values(*new, "extract", "-i")
    assert {"myspack:v1", "full:latest", "full:v1"} < set(found)
    assert any(v.startswith("localhost/winch/debian:") for v in found)
    assert values(*new, "render", "-T", incomplete="c") == ["containerfile"]
    assert values(*new, "recipe", "--image-attribute", incomplete="v") == ["version"]
    assert values(*old, "render", "-T", incomplete="p") == ["parent_kind"]
    assert "devel-trixie" in values(*old, "extract", "-i")


def test_old_selection(new, old):
    images = ["debian:bookworm", "debian:trixie", "devel-bookworm", "devel-trixie"]
    assert values(*old, "build", "-k") == ["debian", "devel"]
    assert values(*old, "build", "-d") == images
    assert values(*old, "list", "-i") == ["all", *images]
    assert values(*old, "list", "-i", incomplete="devel-trixie,devel") == ["devel-trixie,devel-bookworm"]
    assert "x,all" not in values(*old, "list", "-i", incomplete="x,")
    for option in ("-k", "-d", "-i"):
        assert values(*new, "list", option) == []
    assert values(*old, "recipe") == values(*old, "run") == values(*old, "recipe", "--set") == []


def test_config_sources(new, home, monkeypatch):
    assert values("-c", "~/new.toml", "run") == ["dev"]
    monkeypatch.setenv("WINCH_CONFIG", new[1])
    assert values("run") == ["dev"]
    monkeypatch.delenv("WINCH_CONFIG")
    default = home / ".config" / "winch" / "winch.toml"
    default.parent.mkdir(parents=True)
    default.write_text('[winch]\ninclude = "new.toml"\n[run.other]\nimage = "x"\n')
    assert values("run") == ["dev", "other"]


def test_config_files(new, home, monkeypatch):
    assert [i.type for i in items("-c")] == ["file"]
    assert [i.type for i in items("-p")] == ["dir"]
    lib = home / "lib"
    lib.mkdir()
    (lib / "extra.toml").write_text("")
    assert values("-c", incomplete="new.toml,l") == []
    assert values("-c", incomplete="new.toml,lib/") == ["new.toml,lib/extra.toml"]
    assert values("-p", str(lib), "-c") == ["extra.toml", "new.toml"]
    monkeypatch.setenv("WINCH_PATH", str(lib))
    assert values("-c", incomplete="e") == ["extra.toml"]
    assert values("-L", incomplete="d") == ["debug"]


def test_missing_or_broken_config(home, capfd):
    def nothing(*args):
        assert values(*args, "recipe") == values(*args, "run") == []
        assert values(*args, "recipe", "--stack") == values(*args, "recipe", "--set") == []
        assert values(*args, "extract", "-i") == values(*args, "list", "-i") == []

    nothing()
    nothing("-c", "missing.toml")
    assert list(home.iterdir()) == []
    (home / "bad.toml").write_text("not [valid toml")
    nothing("-c", "bad.toml")
    assert capfd.readouterr() == ("", "")
