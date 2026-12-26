"""Exercise dashboard pages and controls through the Streamlit entry point."""

from datetime import timedelta
import json

import pytest
from streamlit.testing.v1 import AppTest

from app.components.theme import fmt_inr
from src.config import PROJECT_ROOT
from src.dashboard_data import HOUR_BAND_OPTIONS, FilterState, fetch_overview_bundle, get_simulator_baseline
from src.unit_economics import compute_break_even


def _open_app() -> AppTest:
    return AppTest.from_file(str(PROJECT_ROOT / "app" / "main.py"), default_timeout=30).run()


def _html(app: AppTest) -> str:
    assert not app.exception
    assert not app.error
    return "\n".join(element.proto.body for element in app.get("html"))


def test_overview_updates_receipt_charts_and_city_store_drilldown() -> None:
    app = _open_app()
    default = fetch_overview_bundle(FilterState())["summary"]
    assert f"{default['total_orders']:,}" in _html(app)
    assert fmt_inr(default["night"]["cm_official_per_order_inr"]) in _html(app)
    assert len(app.get("plotly_chart")) == 3

    app.segmented_control(key="overview_receipt_units").select("Total").run()
    assert fmt_inr(default["night"]["total_cm_official_inr"]) in _html(app)
    chart = next(
        spec for item in app.get("plotly_chart")
        if (spec := json.loads(item.proto.spec))["layout"].get("updatemenus")
    )
    assert {item["label"] for item in chart["layout"]["updatemenus"][0]["buttons"]} == {
        "Night volume", "Order volume", "Night share", "Contribution",
    }
    assert any("Total contribution" in trace["hovertemplate"] for trace in chart["data"])

    city_widget = app.selectbox(key="overview_city")
    city = city_widget.options[1]
    other_city = city_widget.options[2]
    city_widget.select(city).run()
    stores = app.selectbox(key="overview_store")
    store = stores.options[1]
    start, _ = app.date_input(key="overview_dates").value
    end = start + timedelta(days=4)
    stores.select(store)
    app.date_input(key="overview_dates").set_value((start, end))
    app.selectbox(key="overview_hours").select(HOUR_BAND_OPTIONS[3])
    app.selectbox(key="overview_group").select("control").run()
    summary = fetch_overview_bundle(FilterState(city, store, start, end, HOUR_BAND_OPTIONS[3], "control"))["summary"]
    markup = _html(app)
    assert f"{summary['total_orders']:,}" in markup
    assert "Night variable contribution per order" in markup
    assert "Fixed overnight cost</dt>" not in markup
    assert f'<th scope="row" class="" data-label="Store">{store} · {city}</th>' in markup

    app.selectbox(key="overview_city").select(other_city).run()
    assert app.selectbox(key="overview_store").value == "All stores"
    assert store not in app.selectbox(key="overview_store").options
    app.date_input(key="overview_dates").set_value((start,)).run()
    assert "both a start and an end date" in app.info[0].value
    assert not app.exception


def test_simulator_recomputes_using_the_engine_and_resets_to_selected_city() -> None:
    app = _open_app()
    app.switch_page("simulator.py").run()
    assert len(app.get("plotly_chart")) == 1
    city_widget = app.selectbox(key="scenario_city")
    city = city_widget.options[1]
    city_widget.select(city).run()
    baseline = get_simulator_baseline(city)
    assert baseline["orders_per_store_night"] == pytest.approx(app.number_input(key="scenario_orders_per_store_night").value)
    assert fmt_inr(baseline["current_cm_official_per_order"]) in _html(app)

    app.number_input(key="scenario_orders_per_store_night").set_value(50.0)
    app.number_input(key="scenario_avg_delivery_fee").set_value(24.0)
    app.toggle(key="scenario_refunds").set_value(True).run()
    markup = _html(app)
    assert "Refund-adjusted contribution per order" in markup
    fields = ("gross_margin_pct", "avg_gmv", "avg_discount", "avg_rider_cost", "packaging_cost",
              "fixed_store_night_cost", "avg_refunded_gmv")
    expected = compute_break_even(
        **{field: baseline[field] for field in fields}, orders_per_store_night=50.0, avg_delivery_fee=24.0,
    )
    assert fmt_inr(expected["current_cm_per_order_inr"]) in markup

    app.number_input(key="scenario_avg_rider_cost").set_value(999.0).run()
    assert any("More orders alone" in caption.value for caption in app.caption)

    app.button(key="reset_scenario").click().run()
    assert app.selectbox(key="scenario_city").value == city
    assert not app.toggle(key="scenario_refunds").value
    assert app.number_input(key="scenario_avg_delivery_fee").value == pytest.approx(baseline["avg_delivery_fee"])
    assert app.number_input(key="scenario_avg_rider_cost").value == pytest.approx(baseline["avg_rider_cost"])
    assert app.number_input(key="scenario_orders_per_store_night").value == pytest.approx(baseline["orders_per_store_night"])
    assert fmt_inr(baseline["current_cm_official_per_order"]) in _html(app)


def test_city_row_drilldown_survives_navigation_and_reset_reconciles_scope() -> None:
    app = _open_app()
    city = app.selectbox(key="overview_city").options[1]
    app.button(key=f"drill_city_{city}").click().run()
    stores = app.selectbox(key="overview_store")
    store = stores.options[1]
    stores.select(store)
    start = FilterState().start_date
    end = start + timedelta(days=6)
    app.date_input(key="overview_dates").set_value((start, end))
    app.selectbox(key="overview_hours").select(HOUR_BAND_OPTIONS[1])
    app.selectbox(key="overview_group").select("control").run()
    selected = FilterState(city=city, store_id=store, start_date=start, end_date=end,
                           hour_band=HOUR_BAND_OPTIONS[1], experiment_group="control")
    expected = fetch_overview_bundle(selected)["summary"]
    markup = _html(app)
    assert app.selectbox(key="overview_city").value == city
    assert store in markup and f"{expected['total_orders']:,}" in markup
    assert fmt_inr(expected["night"]["variable_cm_official_per_order_inr"]) in markup

    app.switch_page("simulator.py").run()
    app.switch_page("overview.py").run()
    assert app.selectbox(key="overview_city").value == city
    assert app.selectbox(key="overview_store").value == store
    assert app.selectbox(key="overview_group").value == "control"
    assert app.date_input(key="overview_dates").value == (start, end)
    assert f"{expected['total_orders']:,}" in _html(app)

    app.button(key="overview_reset").click().run()
    assert app.selectbox(key="overview_city").value == "All cities"
    assert app.selectbox(key="overview_store").value == "All stores"
    assert app.selectbox(key="overview_hours").value == HOUR_BAND_OPTIONS[0]
    assert app.selectbox(key="overview_group").value == "All users"
    assert app.date_input(key="overview_dates").value == (FilterState().start_date, FilterState().end_date)
    assert "All cities" in _html(app)
    assert store not in _html(app)


def test_zero_volume_shows_fixed_shift_cost_and_undefined_per_order_result() -> None:
    app = _open_app()
    app.switch_page("simulator.py").run()
    baseline = get_simulator_baseline()
    app.number_input(key="scenario_orders_per_store_night").set_value(0.0).run()
    markup = _html(app)
    assert "Zero orders per store-night" in markup
    assert fmt_inr(-baseline["fixed_store_night_cost"]) in markup
    assert "Contribution per store-night" in markup
    assert not app.get("plotly_chart")
    assert any("require a positive order volume" in caption.value for caption in app.caption)


def test_scenario_volume_controls_share_one_value_and_reset() -> None:
    app = _open_app().switch_page("simulator.py").run()
    app.slider(key="scenario_volume_slider").set_value(45.25).run()
    assert app.number_input(key="scenario_orders_per_store_night").value == pytest.approx(45.25)
    app.number_input(key="scenario_orders_per_store_night").set_value(115.75).run()
    assert app.slider(key="scenario_volume_slider").value == pytest.approx(115.75)
    assert "Minimum whole orders" in _html(app)
    app.button(key="reset_scenario").click().run()
    baseline = get_simulator_baseline()
    assert app.number_input(key="scenario_orders_per_store_night").value == pytest.approx(baseline["orders_per_store_night"])
    assert app.slider(key="scenario_volume_slider").value == pytest.approx(round(baseline["orders_per_store_night"], 2))

