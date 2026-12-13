"""Fresh QSettings round trips and defensive preset loading."""
import json

import pytest
from PySide6.QtCore import QSettings

from cove_converter import settings


@pytest.fixture
def store(tmp_path, monkeypatch):
    path = str(tmp_path / "settings.ini")
    monkeypatch.setattr(settings, "QSettings", lambda *args: QSettings(path, QSettings.Format.IniFormat))
    return lambda: QSettings(path, QSettings.Format.IniFormat)


def test_preset_save_restart_apply_delete_and_old_quality(store):
    from cove_converter.settings import PresetStore
    qs = store()
    qs.setValue("quality/jpeg_quality", 81)
    qs.sync()
    assert settings.load_settings().jpeg_quality == 81
    presets = PresetStore()
    presets.save("  Web images\n ", (".jpg", ".webp"), settings.ConversionSettings(jpeg_quality=73))
    restored = PresetStore().load()
    assert list(restored) == ["Web images"]
    preset = restored["Web images"]
    assert preset.targets == (".jpg", ".webp")
    assert preset.settings.jpeg_quality == 73
    assert preset.compatible_targets(".png") == ((".jpg", ".webp"), ())
    assert preset.compatible_targets(".txt") == ((), (".jpg", ".webp"))
    presets.delete("Web images")
    assert not PresetStore().load()


def test_compress_mp4_preset_settings(store):
    assert settings.COMPRESS_MP4_PRESET_NAME == "Compress MP4 (lossy, CRF 28)"
    assert settings.compress_mp4_preset() == settings.ConversionPreset(
        (".mp4",),
        settings.ConversionSettings(
            use_custom_quality=True,
            video_crf=28,
            video_preset="medium",
            audio_bitrate_kbps=128,
            video_codec="h264",
            encoder_pref="auto",
        ),
    )
    assert not store().contains("presets/data")


def test_reserved_preset_name_leaves_saved_presets_unchanged(store):
    presets = settings.PresetStore()
    quality = settings.ConversionSettings(video_crf=21)
    presets.save("My video", (".mkv",), quality)
    saved_data = store().value("presets/data")

    with pytest.raises(ValueError, match="reserved"):
        presets.save(" Compress  MP4 (lossy, CRF 28)\n", (".mp4",), quality)

    assert store().value("presets/data") == saved_data
    assert presets.load() == {"My video": settings.ConversionPreset((".mkv",), quality)}


@pytest.mark.parametrize("raw", ["broken", "[]", '{"version":99}', '{"version":1,"presets":[null,{}, {"name": [], "targets": []}]}'])
def test_corrupt_presets_safe(store, raw):
    store().setValue("presets/data", raw)
    assert not settings.PresetStore().load()


def test_names_limits_targets_and_quality_are_validated(store):
    presets = settings.PresetStore()
    with pytest.raises(ValueError):
        presets.save("\x00\n", (".png",), settings.ConversionSettings())
    with pytest.raises(ValueError):
        presets.save("x" * 81, (".png",), settings.ConversionSettings())
    with pytest.raises(ValueError):
        presets.save("Bad", (".unknown",), settings.ConversionSettings())
    for i in range(32):
        presets.save(str(i), (".png",), settings.ConversionSettings())
    with pytest.raises(ValueError):
        presets.save("Too many", (".png",), settings.ConversionSettings())
    presets.save("0", (".webp",), settings.ConversionSettings())
    assert len(presets.load()) == 32
    store().setValue("presets/data", json.dumps({"version": 1, "presets": [
        {"name": "Old", "targets": [".jpg", ".unknown"], "quality": {"jpeg_quality": "bad", "video_preset": "bad", "use_custom_quality": "false"}}
    ]}))
    loaded = presets.load()["Old"]
    assert loaded.targets == (".jpg",)
    assert loaded.settings.jpeg_quality == 92
    assert loaded.settings.video_preset == "medium"
    assert loaded.settings.use_custom_quality is False
