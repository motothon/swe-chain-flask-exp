import os
import sys

import pytest

import flask


def test_explicit_instance_paths(modules_tmpdir):
    with pytest.raises(ValueError) as excinfo:
        flask.Flask(__name__, instance_path="instance")
    assert "must be absolute" in str(excinfo.value)

    app = flask.Flask(__name__, instance_path=str(modules_tmpdir))
    assert app.instance_path == str(modules_tmpdir)


@pytest.mark.xfail(reason="weird interaction with tox")
def test_main_module_paths(modules_tmpdir, purge_module):
    app = modules_tmpdir.join("main_app.py")
    app.write('import flask\n\napp = flask.Flask("__main__")')
    purge_module("main_app")

    from main_app import app

    here = os.path.abspath(os.getcwd())
    assert app.instance_path == os.path.join(here, "instance")


@pytest.mark.xfail(reason="weird interaction with tox")
def test_uninstalled_module_paths(modules_tmpdir, purge_module):
    app = modules_tmpdir.join("config_module_app.py").write(
        "import os\n"
        "import flask\n"
        "here = os.path.abspath(os.path.dirname(__file__))\n"
        "app = flask.Flask(__name__)\n"
    )
    purge_module("config_module_app")

    from config_module_app import app

    assert app.instance_path == str(modules_tmpdir.join("instance"))


@pytest.mark.xfail(reason="weird interaction with tox")
def test_uninstalled_package_paths(modules_tmpdir, purge_module):
    app = modules_tmpdir.mkdir("config_package_app")
    init = app.join("__init__.py")
    init.write(
        "import os\n"
        "import flask\n"
        "here = os.path.abspath(os.path.dirname(__file__))\n"
        "app = flask.Flask(__name__)\n"
    )
    purge_module("config_package_app")

    from config_package_app import app

    assert app.instance_path == str(modules_tmpdir.join("instance"))


def test_installed_module_paths(
    modules_tmpdir, modules_tmpdir_prefix, purge_module, site_packages, limit_loader
):
    site_packages.join("site_app.py").write(
        "import flask\napp = flask.Flask(__name__)\n"
    )
    purge_module("site_app")

    from site_app import app

    assert app.instance_path == modules_tmpdir.join("var").join("site_app-instance")


def test_installed_package_paths(
    limit_loader, modules_tmpdir, modules_tmpdir_prefix, purge_module, monkeypatch
):
    installed_path = modules_tmpdir.mkdir("path")
    monkeypatch.syspath_prepend(installed_path)

    app = installed_path.mkdir("installed_package")
    init = app.join("__init__.py")
    init.write("import flask\napp = flask.Flask(__name__)")
    purge_module("installed_package")

    from installed_package import app

    assert app.instance_path == modules_tmpdir.join("var").join(
        "installed_package-instance"
    )


def test_prefix_package_paths(
    limit_loader, modules_tmpdir, modules_tmpdir_prefix, purge_module, site_packages
):
    app = site_packages.mkdir("site_package")
    init = app.join("__init__.py")
    init.write("import flask\napp = flask.Flask(__name__)")
    purge_module("site_package")

    import site_package

    assert site_package.app.instance_path == modules_tmpdir.join("var").join(
        "site_package-instance"
    )


def test_egg_installed_paths(install_egg, modules_tmpdir, modules_tmpdir_prefix):
    modules_tmpdir.mkdir("site_egg").join("__init__.py").write(
        "import flask\n\napp = flask.Flask(__name__)"
    )
    install_egg("site_egg")
    try:
        import site_egg

        assert site_egg.app.instance_path == str(
            modules_tmpdir.join("var/").join("site_egg-instance")
        )
    finally:
        if "site_egg" in sys.modules:
            del sys.modules["site_egg"]


@pytest.mark.parametrize("as_module", [False, True])
def test_uninstalled_namespace_paths(tmpdir, monkeypatch, purge_module, as_module):
    def create_namespace(package):
        project = tmpdir.join(f"project-{package}")
        monkeypatch.syspath_prepend(str(project))
        source = "import flask\napp = flask.Flask(__name__)\n"

        if as_module:
            project.join("namespace").join(f"{package}.py").write(source, ensure=True)
        else:
            project.join("namespace").join(package).join("__init__.py").write(
                source, ensure=True
            )

        return project

    # package2 is created first, so the other project comes first on
    # sys.path and in the namespace's search locations.
    project2 = create_namespace("package2")
    _ = create_namespace("package1")
    purge_module("namespace.package2")
    purge_module("namespace")
    sys.modules.pop("namespace", None)

    from namespace.package2 import app

    assert app.instance_path == str(project2.join("instance"))


def test_prefix_sibling_is_not_installed(tmpdir, monkeypatch, purge_module):
    """A path that only shares a string prefix with ``sys.prefix`` is
    not considered installed.
    """
    monkeypatch.setattr(sys, "prefix", str(tmpdir.join("env")))
    project = tmpdir.join("env2")
    project.join("sibling_app.py").write(
        "import flask\napp = flask.Flask(__name__)\n", ensure=True
    )
    monkeypatch.syspath_prepend(str(project))
    purge_module("sibling_app")

    from sibling_app import app

    assert app.instance_path == str(project.join("instance"))


def test_find_package_unresolvable_uses_cwd(monkeypatch):
    import importlib.util

    from flask.scaffold import find_package

    def find_spec(name, *args, **kwargs):
        raise ValueError(f"{name}.__spec__ is None")

    monkeypatch.setattr(importlib.util, "find_spec", find_spec)
    prefix, path = find_package("__main__")
    assert prefix is None
    assert path == os.getcwd()


def test_direct_script_paths(tmp_path):
    """An app created with ``Flask(__name__)`` in a script run directly
    (``__name__ == "__main__"``) uses the script's directory as the root
    path and the working directory for the instance path.
    """
    import subprocess

    script_dir = tmp_path / "project"
    script_dir.mkdir()
    script = script_dir / "app.py"
    script.write_text(
        "import flask\n"
        "app = flask.Flask(__name__)\n"
        "print(app.root_path)\n"
        "print(app.instance_path)\n"
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        [os.path.dirname(os.path.dirname(flask.__file__)), env.get("PYTHONPATH", "")]
    )
    out = subprocess.run(
        [sys.executable, "-W", "error", str(script)],
        cwd=str(tmp_path),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    assert out[0] == str(script_dir)
    assert out[1] == os.path.join(str(tmp_path), "instance")
