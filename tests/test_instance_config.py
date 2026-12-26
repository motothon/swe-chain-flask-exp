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


def test_uninstalled_namespace_paths(tmpdir, monkeypatch, purge_module):
    def create_namespace(package):
        project = tmpdir.join(f"project-{package}")
        monkeypatch.syspath_prepend(str(project))
        project.join("namespace").join(package).join("__init__.py").write(
            "import flask\napp = flask.Flask(__name__)\n", ensure=True
        )
        return project

    project1 = create_namespace("package1")
    # project2 is first on sys.path, so it is the first namespace location
    _ = create_namespace("package2")
    purge_module("namespace.package1")
    purge_module("namespace")

    from namespace.package1 import app

    assert app.instance_path == str(project1.join("instance"))


def test_uninstalled_namespace_module_paths(tmpdir, monkeypatch, purge_module):
    def create_namespace(module):
        project = tmpdir.join(f"project-{module}")
        monkeypatch.syspath_prepend(str(project))
        project.join("nsmodules").join(f"{module}.py").write(
            "import flask\napp = flask.Flask(__name__)\n", ensure=True
        )
        return project

    project1 = create_namespace("module1")
    _ = create_namespace("module2")
    purge_module("nsmodules.module1")
    purge_module("nsmodules")

    from nsmodules.module1 import app

    assert app.instance_path == str(project1.join("instance"))


def test_prefix_requires_path_inside(tmpdir, monkeypatch):
    # A sibling directory sharing a string prefix with sys.prefix is not
    # inside the installation.
    prefix = tmpdir.mkdir("py")
    other = tmpdir.mkdir("py-other")
    monkeypatch.setattr(sys, "prefix", str(prefix))
    monkeypatch.setattr(
        "flask.scaffold._find_package_path", lambda import_name: str(other)
    )
    from flask.scaffold import find_package

    assert find_package("anything") == (None, str(other))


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
    modules_tmpdir, modules_tmpdir_prefix, purge_module, site_packages
):
    site_packages.join("site_app.py").write(
        "import flask\napp = flask.Flask(__name__)\n"
    )
    purge_module("site_app")

    from site_app import app

    assert app.instance_path == modules_tmpdir.join("var").join("site_app-instance")


def test_installed_package_paths(
    modules_tmpdir, modules_tmpdir_prefix, purge_module, monkeypatch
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
    modules_tmpdir, modules_tmpdir_prefix, purge_module, site_packages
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


def test_unresolvable_import_name_uses_cwd():
    from flask.helpers import get_root_path
    from flask.scaffold import _find_package_path

    name = "flask_test_does_not_exist_xyz"
    assert get_root_path(name) == os.getcwd()
    assert _find_package_path(name) == os.getcwd()

    app = flask.Flask(name)
    assert app.root_path == os.getcwd()
    assert app.instance_path == os.path.join(os.getcwd(), "instance")


def test_main_without_spec_uses_cwd(monkeypatch):
    from flask.scaffold import _find_package_path

    main = sys.modules["__main__"]
    monkeypatch.setattr(main, "__spec__", None, raising=False)
    assert _find_package_path("__main__") == os.getcwd()


def test_direct_script_paths(tmp_path):
    import subprocess

    script = tmp_path / "script_app.py"
    script.write_text(
        "import os\n"
        "import flask\n"
        "app = flask.Flask(__name__)\n"
        "print(app.root_path)\n"
        "print(app.instance_path)\n"
    )
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        [os.path.dirname(os.path.dirname(flask.__file__))]
        + [p for p in env.get("PYTHONPATH", "").split(os.pathsep) if p]
    )
    out = subprocess.run(
        [sys.executable, str(script)],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    assert os.path.normcase(out[0]) == os.path.normcase(str(tmp_path))
    assert os.path.normcase(out[1]) == os.path.normcase(str(cwd / "instance"))
