import oracledb
import pandas as pd
import pytest

import eda
import main

from fastapi.testclient import TestClient

# Test client and sample data to test /analytics/revenue-forecast without a real DB
client = TestClient(main.app)

def events_frame(rows):
    columns = ["event_id", "name", "event_date", "capacity", "tickets_sold", "revenue"]
    return pd.DataFrame(rows, columns=columns)

LINEAR_EVENTS = events_frame([
    (1, "A", pd.Timestamp("2027-01-01"), 100, 5, 1000.0),
    (2, "B", pd.Timestamp("2027-02-01"), 200, 10, 2000.0),
    (3, "C", pd.Timestamp("2027-03-01"), 400, 20, 4000.0),
])

def use(monkeypatch, df):
    monkeypatch.setattr(eda, "query_to_dataframe", lambda sql: df.copy())

# Check a normal request returns 200 and the expected forecast values
def test_returns_an_estimate_for_a_valid_capacity(monkeypatch):
    use(monkeypatch, LINEAR_EVENTS)

    response = client.get("/analytics/revenue-forecast", params={"capacity": 300})
    assert response.status_code == 200
    assert response.json() == {"capacity": 300, "estimated_revenue": 3000.0, "trained_on_events": 3}

# Check higher capacities produce higher distinct revenue estimates
def test_larger_capacities_yield_higher_estimates(monkeypatch):
    use(monkeypatch, LINEAR_EVENTS)

    estimates = [client.get("/analytics/revenue-forecast", params={"capacity": c}).json()["estimated_revenue"] for c in (50, 500, 5000)]

    assert estimates == sorted(estimates)
    assert len(set(estimates)) == 3

@pytest.mark.parametrize("capacity", ["0", "-5", "abc", ""])
# Check invalid capacity values return 422
def test_a_capacity_that_is_not_greater_than_zero_answers_422(monkeypatch, capacity):
    use(monkeypatch, LINEAR_EVENTS)

    assert client.get("/analytics/revenue-forecast", params={"capacity": capacity}).status_code == 422

# Check omitting capacity returns 422
def test_a_missing_capacity_answers_422(monkeypatch):
    use(monkeypatch, LINEAR_EVENTS)

    assert client.get("/analytics/revenue-forecast").status_code == 422

# Check events with zero sales are ignored during model training
def test_events_without_sales_are_not_used_for_training(monkeypatch):
    unsold = events_frame([(4, "D", pd.Timestamp("2027-04-01"), 1000, 0, 0.0)])
    use(monkeypatch, pd.concat([LINEAR_EVENTS, unsold], ignore_index=True))

    body = client.get("/analytics/revenue-forecast", params={"capacity": 300}).json()

    assert body["trained_on_events"] == 3
    assert body["estimated_revenue"] == 3000.0

# Check estimated revenue clamps to 0.0 instead of going negative
def test_the_estimate_is_never_negative(monkeypatch):
    falling = events_frame(
        [
            (1, "A", pd.Timestamp("2027-01-01"), 100, 5, 1000.0),
            (2, "B", pd.Timestamp("2027-02-01"), 200, 4, 500.0),
        ]
    )
    use(monkeypatch, falling)

    assert client.get("/analytics/revenue-forecast", params={"capacity": 1000}).json()["estimated_revenue"] == 0.0

# Check 503 is returned when there are fewer events with sales than needed
def test_answers_503_when_there_are_not_enough_events_with_sales(monkeypatch):
    use(monkeypatch, LINEAR_EVENTS.head(1))

    response = client.get("/analytics/revenue-forecast", params={"capacity": 300})

    assert response.status_code == 503
    assert "Not enough events" in response.json()["detail"]

# Check 503 is returned when the database raises an error
def test_answers_503_when_the_database_is_unavailable(monkeypatch):
    def broken(sql):
        raise oracledb.OperationalError("down")

    monkeypatch.setattr(eda, "query_to_dataframe", broken)

    response = client.get("/analytics/revenue-forecast", params={"capacity": 300})

    assert response.status_code == 503
    assert response.json()["detail"] == "The database is unavailable."

# Check returned JSON fields use plain Python int and float types
def test_the_response_values_are_plain_json_numbers(monkeypatch):
    use(monkeypatch, LINEAR_EVENTS)

    body = client.get("/analytics/revenue-forecast", params={"capacity": 300}).json()

    assert isinstance(body["capacity"], int)
    assert isinstance(body["estimated_revenue"], float)
    assert isinstance(body["trained_on_events"], int)