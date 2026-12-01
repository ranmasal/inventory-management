"""
Tests for the restocking order endpoints and the cost/lead-time fields on demand forecasts.
"""
import pytest

from mock_data import restocking_orders


@pytest.fixture(autouse=True)
def clean_restocking_orders():
    """Restocking orders live in memory and persist across the test session.

    Clear the list before and after each test so orders created here never
    leak into other tests or change the GET results of a later test.
    """
    restocking_orders.clear()
    yield
    restocking_orders.clear()


class TestDemandCostAndLeadTime:
    """Demand forecasts carry the unit cost and lead time used for restocking."""

    def test_every_demand_record_has_cost_and_lead_time(self, client):
        response = client.get("/api/demand")
        assert response.status_code == 200

        records = response.json()
        assert len(records) == 9
        for record in records:
            assert record["unit_cost"] > 0, record["item_sku"]
            assert record["lead_time_days"] > 0, record["item_sku"]


class TestCreateRestockingOrder:
    """Test suite for POST /api/restocking-orders."""

    def test_valid_order_returns_201_with_computed_totals(self, client):
        """Total and lead time come from the server's demand data."""
        payload = {
            "items": [
                {"item_sku": "GSK-203", "quantity": 100},  # 100 x 6.75, lead 10 days
                {"item_sku": "MTR-304", "quantity": 2},    # 2 x 410.00, lead 14 days
            ],
            "budget": 2000,
        }
        response = client.post("/api/restocking-orders", json=payload)
        assert response.status_code == 201

        order = response.json()
        assert order["status"] == "Submitted"
        assert order["order_number"].startswith("RST-")
        assert order["total_cost"] == 1495.00
        assert order["budget"] == 2000
        assert order["lead_time_days"] == 14
        assert len(order["items"]) == 2
        assert order["items"][0]["line_total"] == 675.00
        assert order["items"][0]["item_name"] == "High-Temperature Gasket"

    def test_expected_delivery_is_after_created_date(self, client):
        payload = {"items": [{"item_sku": "BRG-102", "quantity": 5}], "budget": 500}
        order = client.post("/api/restocking-orders", json=payload).json()

        assert order["lead_time_days"] == 7
        assert order["expected_delivery"] > order["created_date"]

    def test_client_supplied_unit_cost_is_ignored(self, client):
        """A client cannot lower the price by sending its own unit_cost."""
        payload = {
            "items": [{"item_sku": "GSK-203", "quantity": 100, "unit_cost": 0.01}],
            "budget": 1000,
        }
        order = client.post("/api/restocking-orders", json=payload).json()
        assert order["total_cost"] == 675.00

    def test_order_is_stored_in_memory(self, client):
        client.post("/api/restocking-orders", json={
            "items": [{"item_sku": "GSK-203", "quantity": 1}], "budget": 100
        })
        assert len(restocking_orders) == 1

    def test_empty_items_returns_400(self, client):
        response = client.post("/api/restocking-orders", json={"items": [], "budget": 1000})
        assert response.status_code == 400

    def test_zero_quantity_returns_400(self, client):
        payload = {"items": [{"item_sku": "GSK-203", "quantity": 0}], "budget": 1000}
        assert client.post("/api/restocking-orders", json=payload).status_code == 400

    def test_negative_quantity_returns_400(self, client):
        payload = {"items": [{"item_sku": "GSK-203", "quantity": -3}], "budget": 1000}
        assert client.post("/api/restocking-orders", json=payload).status_code == 400

    def test_unknown_sku_returns_400(self, client):
        payload = {"items": [{"item_sku": "NOPE-999", "quantity": 1}], "budget": 1000}
        response = client.post("/api/restocking-orders", json=payload)
        assert response.status_code == 400
        assert "NOPE-999" in response.json()["detail"]

    def test_duplicate_sku_returns_400(self, client):
        payload = {
            "items": [
                {"item_sku": "GSK-203", "quantity": 1},
                {"item_sku": "GSK-203", "quantity": 2},
            ],
            "budget": 1000,
        }
        assert client.post("/api/restocking-orders", json=payload).status_code == 400

    def test_total_over_budget_returns_400(self, client):
        """2 x 410.00 = 820.00 does not fit a budget of 500."""
        payload = {"items": [{"item_sku": "MTR-304", "quantity": 2}], "budget": 500}
        response = client.post("/api/restocking-orders", json=payload)
        assert response.status_code == 400
        assert "over the budget" in response.json()["detail"]
        assert restocking_orders == []

    def test_negative_budget_returns_400(self, client):
        payload = {"items": [{"item_sku": "GSK-203", "quantity": 1}], "budget": -1}
        assert client.post("/api/restocking-orders", json=payload).status_code == 400

    def test_missing_budget_returns_422(self, client):
        """Pydantic validation rejects a request without a budget."""
        payload = {"items": [{"item_sku": "GSK-203", "quantity": 1}]}
        assert client.post("/api/restocking-orders", json=payload).status_code == 422

    @pytest.mark.parametrize("budget", ["NaN", "Infinity", "-Infinity"])
    def test_non_finite_budget_is_rejected_and_not_stored(self, client, budget):
        """NaN and Infinity budgets would otherwise pass every comparison and be stored.

        The raw JSON is sent as text because the json= argument cannot emit NaN.
        """
        body = '{"items": [{"item_sku": "GSK-203", "quantity": 1}], "budget": %s}' % budget
        response = client.post(
            "/api/restocking-orders", content=body, headers={"content-type": "application/json"}
        )
        # A clean 400 with a readable message, not a 500 from an unserializable error body
        assert response.status_code == 400
        assert "finite" in response.json()["detail"]
        assert restocking_orders == []

    def test_budget_above_slider_maximum_returns_400(self, client):
        """The slider tops out at 50,000, so a larger budget is not a real request."""
        payload = {"items": [{"item_sku": "GSK-203", "quantity": 1}], "budget": 50001}
        assert client.post("/api/restocking-orders", json=payload).status_code == 400
        assert restocking_orders == []

    @pytest.mark.parametrize("quantity", [100001, 10**400])
    def test_huge_quantity_returns_422_not_500(self, client, quantity):
        """An unbounded quantity used to overflow the line total and return a 500."""
        body = '{"items": [{"item_sku": "GSK-203", "quantity": %d}], "budget": 50000}' % quantity
        response = client.post(
            "/api/restocking-orders", content=body, headers={"content-type": "application/json"}
        )
        assert response.status_code == 422
        assert restocking_orders == []

    def test_total_exactly_equal_to_budget_is_accepted(self, client):
        """The over-budget check uses >, so spending the whole budget is allowed."""
        # 4 x 6.75 = 27.00
        payload = {"items": [{"item_sku": "GSK-203", "quantity": 4}], "budget": 27}
        response = client.post("/api/restocking-orders", json=payload)
        assert response.status_code == 201
        assert response.json()["total_cost"] == 27.0

    def test_order_numbers_and_ids_are_sequential(self, client):
        payload = {"items": [{"item_sku": "GSK-203", "quantity": 1}], "budget": 100}
        first = client.post("/api/restocking-orders", json=payload).json()
        second = client.post("/api/restocking-orders", json=payload).json()

        assert [first["id"], second["id"]] == ["1", "2"]
        assert first["order_number"].endswith("-0001")
        assert second["order_number"].endswith("-0002")


class TestListRestockingOrders:
    """Test suite for GET /api/restocking-orders."""

    def test_empty_list_before_any_orders(self, client):
        response = client.get("/api/restocking-orders")
        assert response.status_code == 200
        assert response.json() == []

    def test_lists_orders_newest_first(self, client):
        first = client.post("/api/restocking-orders", json={
            "items": [{"item_sku": "GSK-203", "quantity": 1}], "budget": 100
        }).json()
        second = client.post("/api/restocking-orders", json={
            "items": [{"item_sku": "BRG-102", "quantity": 1}], "budget": 100
        }).json()

        listed = client.get("/api/restocking-orders").json()
        assert [o["id"] for o in listed] == [second["id"], first["id"]]
