import os

from libs import image_files
from libs.constants import IMAGE_EXTENSIONS


def _touch(path):
    with open(path, "w") as f:
        f.write("x")


def test_list_images_skips_sidecars_and_sorts(tmp_path):
    for name in ("b.png", "a.TIF", "a.tfw", "b.pgw", "c.asc", "notes.txt", "d.aux.xml"):
        _touch(tmp_path / name)
    assert image_files.list_images(str(tmp_path)) == ["a.TIF", "b.png", "c.asc"]
    assert image_files.list_images(str(tmp_path / "missing")) == []


def test_find_image_prefers_exact_name_then_stem(tmp_path):
    for name in ("x.png", "x.tif", "x.tfw", "y.jp2", "y.j2w"):
        _touch(tmp_path / name)
    d = str(tmp_path)
    assert image_files.find_image(d, "x.png") == os.path.join(d, "x.png")
    # different extension in another channel: first in IMAGE_EXTENSIONS order
    assert image_files.find_image(d, "x.jpg") == os.path.join(d, "x.tif")
    assert image_files.find_image(d, "y.tif") == os.path.join(d, "y.jp2")
    assert image_files.find_image(d, "z.tif") is None


def test_find_stem_is_case_insensitive_on_extension(tmp_path):
    _touch(tmp_path / "scene.TIF")
    index = image_files.ImageIndex(str(tmp_path))
    assert index.find_stem("scene") == str(tmp_path / "scene.TIF")


def test_lookup_includes_subdirectories(tmp_path):
    (tmp_path / "2024" / "may").mkdir(parents=True)
    for name in ("2024/may/a.tif", "2024/b.png", "c.png"):
        _touch(tmp_path / name)
    d = str(tmp_path)
    assert image_files.find_image(d, "a.png") == os.path.join(d, "2024", "may", "a.tif")
    assert image_files.find_image(d, "b.png") == os.path.join(d, "2024", "b.png")
    assert image_files.find_image(d, "zzz.png") is None
    index = image_files.ImageIndex(d)
    assert index.names == ["b.png", "a.tif", "c.png"]  # sorted by path
    assert index.find_stem("a") == os.path.join(d, "2024", "may", "a.tif")
    assert image_files.find_sample_image(str(tmp_path / "2024" )) == os.path.join(d, "2024", "b.png")


def test_index_prefers_top_level_and_warns_about_duplicates(tmp_path, caplog):
    (tmp_path / "sub").mkdir()
    for name in ("a.png", "sub/a.tif", "sub/b.png"):
        _touch(tmp_path / name)
    index = image_files.ImageIndex(str(tmp_path))
    assert index.find("a.jpg") == str(tmp_path / "a.png")
    assert index.find("a.tif") == str(tmp_path / "sub" / "a.tif")  # exact name wins
    assert "1 image name(s) occur more than once" in caplog.text
    caplog.clear()
    image_files.ImageIndex(str(tmp_path / "sub"))
    assert caplog.text == ""


def test_find_sample_image(tmp_path):
    d = str(tmp_path)
    assert image_files.find_sample_image(d) is None
    for name in ("b.png", "a.tif", "a.tfw"):
        _touch(tmp_path / name)
    assert image_files.find_sample_image(d) == os.path.join(d, "a.tif")
    assert image_files.find_sample_image(d, "b.tif") == os.path.join(d, "b.png")
    assert image_files.find_sample_image(d, "zzz.png") == os.path.join(d, "a.tif")


def test_read_world_file(tmp_path):
    img = tmp_path / "ortho.png"
    _touch(img)
    assert image_files.read_world_file(str(img)) is None
    (tmp_path / "ortho.pgw").write_text("0.5\n0\n0\n-0.5\n100.25\n200.75\n")
    assert image_files.read_world_file(str(img)) == [0.5, 0.0, 0.0, -0.5, 100.25, 200.75]


def test_gui_and_library_share_extensions():
    from libs.geo_reader import GEO_EXTENSIONS

    assert set(GEO_EXTENSIONS) <= set(IMAGE_EXTENSIONS)
    assert all(ext == ext.lower() and ext.startswith(".") for ext in IMAGE_EXTENSIONS)


def test_read_prj_crs(tmp_path, caplog):
    pyproj = __import__("pytest").importorskip("pyproj")
    raster = str(tmp_path / "a.tif")
    assert image_files.read_prj_crs(raster) is None  # no sidecar

    (tmp_path / "a.prj").write_text(pyproj.CRS.from_epsg(2180).to_wkt(), encoding="utf-8")
    assert image_files.read_prj_crs(raster).to_epsg() == 2180

    (tmp_path / "a.prj").write_text("not a CRS", encoding="utf-8")
    assert image_files.read_prj_crs(raster) is None
    assert "Ignoring invalid CRS" in caplog.text


def test_scan_images_is_recursive_and_sorted(tmp_path):
    (tmp_path / "sub").mkdir()
    for name in ("B.png", "a.tif", "a.tfw", "sub/c.jpg", "notes.txt"):
        _touch(tmp_path / name)
    got = image_files.scan_images(str(tmp_path))
    assert [os.path.relpath(p, tmp_path) for p in got] == ["a.tif", "B.png", os.path.join("sub", "c.jpg")]
    assert all(os.path.isabs(p) for p in got)
    assert image_files.scan_images(str(tmp_path / "missing")) == []
