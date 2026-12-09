from fastapi.testclient import TestClient

from main import app


def test_docs_is_available():
    with TestClient(app) as client:
        response = client.get("/docs")

    assert response.status_code == 200


def test_graphql_returns_requested_product_fields():
    with TestClient(app) as client:
        response = client.post(
            "/graphql",
            json={"query": "{ product(id: 1) { name price } }"},
        )

    assert response.status_code == 200
    assert response.json()["data"]["product"]["name"] == "Книга"
