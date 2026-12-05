"""初回の同意と、書き出し先の保存。"""
import yaml

from recorder import consent
from recorder.config import load_config


def test_consent_roundtrip_and_export_dir(tmp_path):
    d = str(tmp_path)
    assert not consent.has_consent(d)
    (tmp_path / "config.yaml").write_text("screenshot:\n  periodic_sec: 60\n", encoding="utf-8")
    consent.save_consent(d, "G:\\マイドライブ\\pcsousa\\incoming")
    assert consent.has_consent(d)
    data = yaml.safe_load((tmp_path / "config.yaml").read_text(encoding="utf-8"))
    assert data["screenshot"]["periodic_sec"] == 60                  # 既存の設定は残る
    cfg = load_config(str(tmp_path / "config.yaml"))
    assert cfg.export.out_dir.endswith("incoming") and cfg.screenshot.periodic_sec == 60


def test_old_consent_version_asks_again(tmp_path):
    (tmp_path / consent.CONSENT_FILE).write_text('{"version": 0}', encoding="utf-8")
    assert not consent.has_consent(str(tmp_path))


def test_consent_without_export_keeps_config_untouched(tmp_path):
    consent.save_consent(str(tmp_path), "")
    assert consent.has_consent(str(tmp_path)) and not (tmp_path / "config.yaml").exists()
