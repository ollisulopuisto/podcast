"""Every app declares what it imports, and is packaged from only that.

The workspace installs every member into one environment, so a module that
only a sibling declares imports fine in every test and on every developer's
Mac. The packages were built in that environment too, and it failed both ways:
autoraffkat shipped PyTorch, pyarrow and pandas (over 600 MB unpacked, none of
it used), and nothing noticed that autoraffkat used ``nhsx`` and Podcast Magic
``soundfile`` without declaring them.
"""

from __future__ import annotations

import ast
import importlib.util
import re
import subprocess
import sys
import tomllib
from importlib.metadata import packages_distributions
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LOCK = {
    package["name"]: package
    for package in tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))["package"]
}

#: Imports that may be missing, with the reason. Each one is caught in the code.
OPTIONAL = {
    ("speechmix", "mlx"): "the GPU path; without it the same numbers come from scipy",
    ("speechmix", "AppKit"): "the plug-in window on a Mac; the hosts bring it with pywebview",
    ("wordalign", "torch"): "only when the aligner is made; the caller declares it",
    ("wordalign", "torchaudio"): "only when the aligner is made; the caller declares it",
}


#: Imports named otherwise than their distribution, for the ones a Linux runner
#: does not install. Everything else missing there is looked up by its own name.
#: On a Mac, where they are installed, the table itself is checked.
MAC_ONLY = {
    "AVFoundation": "pyobjc-framework-avfoundation",
    "AppKit": "pyobjc-framework-cocoa",
    "CoreMedia": "pyobjc-framework-coremedia",
    "Foundation": "pyobjc-framework-cocoa",
    "PyObjCTools": "pyobjc-core",
    "Quartz": "pyobjc-framework-quartz",
    "objc": "pyobjc-core",
}


def _canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _manifest(member: Path) -> dict:
    return tomllib.loads((member / "pyproject.toml").read_text(encoding="utf-8"))


MEMBERS = {
    _manifest(path.parent)["project"]["name"]: path.parent
    for path in sorted([*ROOT.glob("apps/*/pyproject.toml"), *ROOT.glob("packages/*/pyproject.toml")])
}


def closure(name: str, extras: tuple[str, ...] = (), *, seen: set | None = None) -> set[str]:
    """What the lock file installs for ``name``, on some platform."""
    seen = set() if seen is None else seen
    package = LOCK[name]
    wanted = [] if (name, "") in seen else list(package.get("dependencies", ()))
    seen.add((name, ""))
    for extra in extras:
        if (name, extra) not in seen:
            seen.add((name, extra))
            wanted += package.get("optional-dependencies", {}).get(extra, ())
    for need in wanted:
        closure(need["name"], tuple(need.get("extra", ())), seen=seen)
    return {found for found, _ in seen}


def every_extra(name: str) -> tuple[str, ...]:
    return tuple(LOCK[name].get("optional-dependencies", {}))


def imported(folder: Path) -> dict[str, str]:
    """Top-level module -> one file that imports it."""
    found: dict[str, str] = {}
    for source in sorted(folder.rglob("*.py")):
        for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            else:
                continue
            for module in names:
                found.setdefault(module.split(".")[0], str(source.relative_to(ROOT)))
    return found


@pytest.mark.parametrize("member", MEMBERS)
def test_a_member_declares_what_it_imports(member):
    folder = MEMBERS[member] / "src"
    if not folder.is_dir():
        pytest.skip("scripts only, no installed package")
    owners = packages_distributions()
    # The workspace's own packages are installed as links, without a file list.
    for name, path in MEMBERS.items():
        for package in (path / "src").glob("*"):
            owners.setdefault(package.stem, []).append(name)
    installed = closure(member, every_extra(member))
    undeclared = {}
    for module, where in imported(folder).items():
        if module in sys.stdlib_module_names or (member, module) in OPTIONAL:
            continue
        if (folder / module).exists() or (folder / f"{module}.py").exists():
            continue
        named = owners.get(module) or [MAC_ONLY.get(module, module)]
        providers = {_canonical(dist) for dist in named}
        if not providers & installed:
            undeclared[module] = (where, sorted(providers))
    assert not undeclared, undeclared


@pytest.mark.skipif(sys.platform != "darwin", reason="these exist only on a Mac")
def test_the_mac_only_names_are_right():
    owners = packages_distributions()
    wrong = {module: owners.get(module) for module, dist in MAC_ONLY.items()
             if dist not in {_canonical(owner) for owner in owners.get(module, ())}}
    assert not wrong, wrong


def _build_script(app: str):
    path = ROOT / "apps" / app / "scripts" / "build_app.py"
    spec = importlib.util.spec_from_file_location(f"build_{app.replace('-', '_')}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("app", ["autoraffkat", "podcast-magic"])
def test_a_package_is_built_from_the_apps_own_dependencies(app, monkeypatch):
    monkeypatch.setenv("UV", "/opt/uv")
    command = _build_script(app).pyinstaller_command(clean=True)
    assert command[:2] == ["/opt/uv", "run"]
    assert {"--isolated", "--locked"} <= set(command)
    assert command[command.index("--package") + 1] == app
    assert "--all-packages" not in command
    assert command[-6:-1] == ["python", "-m", "PyInstaller", "--clean", "-y"]
    assert Path(command[-1]).name == f"{app}.spec"


def test_every_engine_is_packed_on_a_mac_and_only_the_portable_ones_elsewhere():
    build = _build_script("podcast-magic")
    assert "--all-extras" in build.pyinstaller_command(platform="darwin")
    for platform in ("win32", "linux"):
        command = build.pyinstaller_command(platform=platform)
        chosen = {command[i + 1] for i, word in enumerate(command) if word == "--extra"}
        assert chosen == {"faster", "align"}


@pytest.mark.parametrize("unused", ["torch", "pyarrow", "pandas", "scikit-learn", "grpcio", "mlx"])
def test_autoraffkat_does_not_ship_what_it_never_uses(unused):
    assert unused not in closure("autoraffkat", every_extra("autoraffkat"))


@pytest.mark.parametrize("unused", ["pyarrow", "pandas", "scikit-learn", "matplotlib", "grpcio"])
def test_podcast_magic_does_not_ship_what_it_never_uses(unused):
    assert unused not in closure("podcast-magic", every_extra("podcast-magic"))


def test_podcast_magic_ships_its_word_aligner():
    """It worked in the released app only because a sibling installed torchaudio."""
    assert {"torch", "torchaudio"} <= closure("podcast-magic", ("align",))


SPECS = sorted(ROOT.glob("apps/*/*.spec"))


def _started_file(spec: Path) -> Path:
    """The script a spec hands to PyInstaller: ``Analysis([str(…)], …)``."""
    tree = ast.parse(spec.read_text(encoding="utf-8"))
    names = {"BASE_DIR": spec.parent, "SRC_DIR": spec.parent / "src", "str": str}
    names |= {
        node.targets[0].id: node.value.value
        for node in tree.body
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
        and isinstance(node.value, ast.Constant)
    }
    call = next(node for node in ast.walk(tree) if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name) and node.func.id == "Analysis")
    path = eval(compile(ast.Expression(call.args[0].elts[0]), str(spec), "eval"), names)
    return Path(path)


@pytest.mark.parametrize("spec", SPECS, ids=lambda spec: spec.stem)
def test_the_file_a_package_starts_with_runs_on_its_own(spec):
    """PyInstaller runs it as a plain script, not as part of a package.

    Podcast Magic's was ``__main__.py`` with relative imports: every packaged
    version ended at line 16, and no build step ever started the app.
    """
    done = subprocess.run([sys.executable, str(_started_file(spec)), "--help"],
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-600:]
    assert "usage:" in done.stdout
