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


@pytest.mark.parametrize("submodule_is_package", [True, False])
def test_namespace_package_instance_path_uses_submodule_location(
    tmp_path, monkeypatch, purge_module, submodule_is_package
):
    """A namespace package split across several sys.path entries uses
    the instance folder of the project that provides the app."""
    project1 = tmp_path / "project1"
    project2 = tmp_path / "project2"
    (project1 / "ns_split" / "other").mkdir(parents=True)
    (project1 / "ns_split" / "other" / "__init__.py").write_text("")
    app_src = "import flask\napp = flask.Flask(__name__)\n"

    if submodule_is_package:
        (project2 / "ns_split" / "app_pkg").mkdir(parents=True)
        (project2 / "ns_split" / "app_pkg" / "__init__.py").write_text(app_src)
    else:
        (project2 / "ns_split").mkdir(parents=True)
        (project2 / "ns_split" / "app_pkg.py").write_text(app_src)

    # project1 comes first on sys.path, so it is the first namespace location
    monkeypatch.syspath_prepend(str(project2))
    monkeypatch.syspath_prepend(str(project1))
    purge_module("ns_split")
    purge_module("ns_split.app_pkg")

    from ns_split.app_pkg import app

    assert app.instance_path == str(project2 / "instance")


def test_namespace_package_first_location_used_for_root(
    tmp_path, monkeypatch, purge_module
):
    project1 = tmp_path / "project1"
    project2 = tmp_path / "project2"
    (project1 / "ns_root").mkdir(parents=True)
    (project2 / "ns_root").mkdir(parents=True)
    monkeypatch.syspath_prepend(str(project2))
    monkeypatch.syspath_prepend(str(project1))
    purge_module("ns_root")

    app = flask.Flask("ns_root")
    assert app.instance_path == str(project1 / "instance")


def test_prefix_sibling_dir_is_not_installed(tmp_path, monkeypatch, purge_module):
    """A directory that merely shares a string prefix with sys.prefix is
    not inside the Python installation."""
    prefix = tmp_path / "python"
    prefix.mkdir()
    project = tmp_path / "python-project"
    project.mkdir()
    (project / "prefix_sibling_app.py").write_text(
        "import flask\napp = flask.Flask(__name__)\n"
    )
    monkeypatch.setattr(sys, "prefix", str(prefix))
    monkeypatch.syspath_prepend(str(project))
    purge_module("prefix_sibling_app")

    from prefix_sibling_app import app

    assert app.instance_path == str(project / "instance")
