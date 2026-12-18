"""Verification tests for Docker Compose Celery healthcheck definitions."""

from pathlib import Path

import yaml


def test_celery_services_do_not_use_http_healthcheck():
    compose_path = Path(__file__).resolve().parents[3] / "docker-compose.yml"
    data = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    services = data["services"]

    worker_hc = " ".join(services["celery_worker"]["healthcheck"]["test"])
    assert "inspect ping" in worker_hc
    assert "localhost:8000" not in worker_hc

    beat_hc = " ".join(services["celery_beat"]["healthcheck"]["test"])
    assert "/proc" in beat_hc
    assert "beat" in beat_hc
    assert "localhost:8000" not in beat_hc


def test_frontend_healthcheck_uses_ipv4_loopback():
    compose_path = Path(__file__).resolve().parents[3] / "docker-compose.yml"
    data = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    frontend_hc = " ".join(data["services"]["frontend"]["healthcheck"]["test"])
    assert "http://127.0.0.1/" in frontend_hc
    assert "http://localhost/" not in frontend_hc

    dockerfile_path = Path(__file__).resolve().parents[3] / "infrastructure" / "docker" / "frontend.Dockerfile"
    df_text = dockerfile_path.read_text(encoding="utf-8")
    assert "http://127.0.0.1/" in df_text
    assert "http://localhost/" not in df_text
