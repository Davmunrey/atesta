import inspect

from atesta_api.main import app, health
from fastapi.testclient import TestClient


def test_health() -> None:
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_needs_no_worker_thread() -> None:
    """The load balancer replaces a task that does not answer while all its threads are busy."""
    assert inspect.iscoroutinefunction(health)
