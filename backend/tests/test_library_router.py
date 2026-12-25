from fastapi.testclient import TestClient

from app.engine import library
from app.main import app
from app.models import LibrarySync, User
from app.sessions import create_session_token


def test_library_status_reports_the_latest_sync(test_db_session):
    library.clear_memory()
    user = User(spotify_user_id="u1", access_token="abc", refresh_token="xyz")
    test_db_session.add(user)
    test_db_session.commit()
    test_db_session.add(LibrarySync(user_id=user.id, status="running", songs=0))
    test_db_session.commit()
    client = TestClient(app)
    client.cookies.set("attune_session", create_session_token("u1"))

    response = client.get("/library/status")

    assert response.status_code == 200
    assert response.json() == {"status": "running", "songs": 0, "finished_at": None}


def test_library_status_requires_login():
    assert TestClient(app).get("/library/status").status_code == 401
