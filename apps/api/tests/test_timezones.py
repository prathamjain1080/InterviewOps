import os
import subprocess
import sys

import pytest


def round_body(timezone):
    return {
        "title": "Technical interview",
        "track": "software-fundamentals",
        "starts_at": "2026-12-01T10:00:00+05:30",
        "timezone": timezone,
    }


def test_timezone_data_available_without_system_database():
    # Slim containers may have no OS timezone database. Exercise the actual
    # packaged-data fallback in a fresh interpreter without cached ZoneInfo objects.
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "from datetime import datetime, timedelta; from zoneinfo import ZoneInfo, TZPATH; "
                "assert TZPATH == (); "
                "assert all(datetime(2026, 12, 1, tzinfo=ZoneInfo(name)).utcoffset() == timedelta(hours=5, minutes=30) "
                "for name in ('Asia/Calcutta', 'Asia/Kolkata')); "
                "assert datetime(2026, 12, 1, tzinfo=ZoneInfo('UTC')).utcoffset() == timedelta(0)"
            ),
        ],
        env={**os.environ, "PYTHONTZPATH": ""},
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("timezone", ["Asia/Calcutta", "Asia/Kolkata"])
def test_round_accepts_india_timezone_aliases(client, opportunity, timezone):
    response = client.post(f"/opportunities/{opportunity['id']}/rounds", json=round_body(timezone))
    assert response.status_code == 200, response.text
    created = response.json()
    assert created["timezone"] == timezone
    updated = client.patch(
        f"/rounds/{created['id']}", json={**round_body(timezone), "title": "Updated round"}
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["timezone"] == timezone


@pytest.mark.parametrize("timezone", ["Mars/Olympus", "/etc/passwd", "../UTC"])
def test_invalid_timezone_returns_validation_error(client, opportunity, timezone):
    created = client.post(f"/opportunities/{opportunity['id']}/rounds", json=round_body("UTC")).json()
    responses = [
        client.post(f"/opportunities/{opportunity['id']}/rounds", json=round_body(timezone)),
        client.patch(f"/rounds/{created['id']}", json=round_body(timezone)),
        client.post(
            "/schedule",
            json={"start": "2026-12-01T09:00:00Z", "end": "2026-12-01T12:00:00Z", "timezone": timezone},
        ),
    ]
    for response in responses:
        assert response.status_code == 422, response.text
        assert any(error["loc"] == ["body", "timezone"] for error in response.json()["detail"])
