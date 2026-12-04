"""L3 ledgers: PowerLedger power-margin helpers and FlowLedger contract queries (offline unit tests)."""

from __future__ import annotations

import math

import pytest

from server.core.utils import CommandError
from server.world.flow import (
    METER_OVERCAPACITY_RATIO,
    FlowContract,
    FlowInvariantError,
    FlowLedger,
    FlowLedgerState,
)
from server.world.power import (
    POWER_MARGIN_LIMIT,
    PowerInvariantError,
    PowerLedger,
    PowerLedgerState,
    PowerNetworkRecord,
)


# ---------------------------------------------------------------------------
# PowerNetworkRecord
# ---------------------------------------------------------------------------


def test_utilization_zero_capacity() -> None:
    idle = PowerNetworkRecord(network_id="idle")
    assert idle.utilization == 0.0

    starved = PowerNetworkRecord(network_id="starved", peak_demand_mw=10.0)
    assert math.isinf(starved.utilization)
    assert starved.utilization > 0


def test_utilization_ratio() -> None:
    net = PowerNetworkRecord(network_id="n", installed_capacity_mw=200.0, peak_demand_mw=150.0)
    assert net.utilization == pytest.approx(0.75)


def test_headroom_mw_surplus_boundary_and_deficit() -> None:
    surplus = PowerNetworkRecord(network_id="s", installed_capacity_mw=100.0, peak_demand_mw=50.0)
    assert surplus.headroom_mw == pytest.approx(100.0 * POWER_MARGIN_LIMIT - 50.0)

    boundary = PowerNetworkRecord(network_id="b", installed_capacity_mw=100.0, peak_demand_mw=95.0)
    assert boundary.headroom_mw == pytest.approx(0.0, abs=1e-9)

    deficit = PowerNetworkRecord(network_id="d", installed_capacity_mw=100.0, peak_demand_mw=120.0)
    assert deficit.headroom_mw == pytest.approx(-25.0)


def test_recompute_totals_keeps_manual_totals_unless_forced() -> None:
    net = PowerNetworkRecord(
        network_id="n",
        installed_capacity_mw=500.0,
        peak_demand_mw=400.0,
    )
    net.recompute_totals()
    assert net.installed_capacity_mw == pytest.approx(500.0)
    assert net.peak_demand_mw == pytest.approx(400.0)


def test_recompute_totals_sums_and_rounds_entries() -> None:
    net = PowerNetworkRecord(network_id="n")
    net.generators = {"steam": 30.0, "solar": 12.3456789012345}
    net.loads = {"assembler": 20.0, "inserter": 0.5}
    net.recompute_totals()
    assert net.installed_capacity_mw == pytest.approx(42.345679, abs=1e-6)
    assert net.peak_demand_mw == pytest.approx(20.5)


def test_recompute_totals_force_flags_with_empty_entries() -> None:
    net = PowerNetworkRecord(network_id="n", installed_capacity_mw=100.0, peak_demand_mw=60.0)
    net.recompute_totals(force_loads=True)
    assert net.installed_capacity_mw == pytest.approx(100.0)
    assert net.peak_demand_mw == pytest.approx(0.0)

    net.recompute_totals(force_generators=True)
    assert net.installed_capacity_mw == pytest.approx(0.0)


# ---------------------------------------------------------------------------
# PowerLedger queries
# ---------------------------------------------------------------------------


def _ledger(*nets: PowerNetworkRecord) -> PowerLedger:
    return PowerLedger(PowerLedgerState(networks={n.network_id: n for n in nets}))


def test_network_missing_id_returns_zero_default_without_mutating_state() -> None:
    ledger = _ledger(PowerNetworkRecord(network_id="main", installed_capacity_mw=10.0))
    ghost = ledger.network("ghost")
    assert ghost.network_id == "ghost"
    assert ghost.installed_capacity_mw == 0.0
    assert ghost.peak_demand_mw == 0.0
    assert ghost.generators == {}
    assert ghost.loads == {}
    assert list(ledger.state.networks) == ["main"]


def test_network_default_argument_is_main() -> None:
    ledger = _ledger(PowerNetworkRecord(network_id="main", installed_capacity_mw=42.0))
    assert ledger.network().installed_capacity_mw == pytest.approx(42.0)


def test_totals_aggregate_across_networks_and_scope_by_id() -> None:
    ledger = _ledger(
        PowerNetworkRecord(network_id="a", installed_capacity_mw=100.0, peak_demand_mw=40.0),
        PowerNetworkRecord(network_id="b", installed_capacity_mw=50.0, peak_demand_mw=25.0),
    )
    assert ledger.total_capacity_mw() == pytest.approx(150.0)
    assert ledger.total_demand_mw() == pytest.approx(65.0)
    assert ledger.total_capacity_mw("b") == pytest.approx(50.0)
    assert ledger.total_demand_mw("b") == pytest.approx(25.0)
    assert ledger.total_capacity_mw("missing") == pytest.approx(0.0)
    assert ledger.total_demand_mw("missing") == pytest.approx(0.0)


def test_deficit_for_delta_within_margin_is_zero() -> None:
    ledger = _ledger(PowerNetworkRecord(network_id="main", installed_capacity_mw=100.0, peak_demand_mw=50.0))
    assert ledger.deficit_for_delta_mw(10.0) == pytest.approx(0.0)


def test_deficit_for_delta_exceeding_margin() -> None:
    ledger = _ledger(PowerNetworkRecord(network_id="main", installed_capacity_mw=100.0, peak_demand_mw=90.0))
    # (90 + 10) / 0.95 = 105.263... -> 5.263... MW short
    assert ledger.deficit_for_delta_mw(10.0) == pytest.approx(100.0 / POWER_MARGIN_LIMIT - 100.0)


def test_deficit_for_zero_and_negative_delta_ignores_shrinkage() -> None:
    ledger = _ledger(PowerNetworkRecord(network_id="main", installed_capacity_mw=100.0, peak_demand_mw=90.0))
    assert ledger.deficit_for_delta_mw(0.0) == pytest.approx(0.0)
    assert ledger.deficit_for_delta_mw(-50.0) == pytest.approx(0.0)

    overloaded = _ledger(PowerNetworkRecord(network_id="main", installed_capacity_mw=100.0, peak_demand_mw=100.0))
    assert overloaded.deficit_for_delta_mw(0.0) == pytest.approx(100.0 / POWER_MARGIN_LIMIT - 100.0)
    assert overloaded.deficit_for_delta_mw(-10.0) == pytest.approx(100.0 / POWER_MARGIN_LIMIT - 100.0)


def test_deficit_for_delta_uses_named_network() -> None:
    ledger = _ledger(
        PowerNetworkRecord(network_id="main", installed_capacity_mw=100.0, peak_demand_mw=10.0),
        PowerNetworkRecord(network_id="outpost", installed_capacity_mw=10.0, peak_demand_mw=9.0),
    )
    assert ledger.deficit_for_delta_mw(1.0) == pytest.approx(0.0)
    assert ledger.deficit_for_delta_mw(1.0, network_id="outpost") == pytest.approx(10.0 / POWER_MARGIN_LIMIT - 10.0)


def test_assert_margin_ok_accepts_exact_95_percent_boundary() -> None:
    ledger = _ledger(PowerNetworkRecord(network_id="main", installed_capacity_mw=100.0, peak_demand_mw=95.0))
    ledger.assert_margin_ok()


def test_assert_margin_ok_rejects_overload() -> None:
    ledger = _ledger(PowerNetworkRecord(network_id="main", installed_capacity_mw=100.0, peak_demand_mw=96.0))
    with pytest.raises(PowerInvariantError):
        ledger.assert_margin_ok()


def test_assert_margin_ok_prerequisite_power_step_exempts() -> None:
    ledger = _ledger(PowerNetworkRecord(network_id="main", installed_capacity_mw=100.0, peak_demand_mw=200.0))
    ledger.assert_margin_ok(has_prerequisite_power_step=True)


def test_assert_margin_ok_cold_start_only_exempts_zero_capacity() -> None:
    cold = _ledger(PowerNetworkRecord(network_id="main", peak_demand_mw=50.0))
    cold.assert_margin_ok(allow_cold_start=True)

    not_cold = _ledger(PowerNetworkRecord(network_id="main", installed_capacity_mw=10.0, peak_demand_mw=50.0))
    with pytest.raises(PowerInvariantError):
        not_cold.assert_margin_ok(allow_cold_start=True)


def test_assert_margin_ok_skips_idle_network() -> None:
    ledger = _ledger(PowerNetworkRecord(network_id="main", installed_capacity_mw=0.0, peak_demand_mw=0.0))
    ledger.assert_margin_ok()


@pytest.mark.parametrize("bad_mw", [float("nan"), float("inf"), -1.0])
def test_assert_margin_ok_rejects_bad_generator(bad_mw: float) -> None:
    ledger = _ledger(PowerNetworkRecord(network_id="main", generators={"steam": bad_mw}))
    with pytest.raises(PowerInvariantError):
        ledger.assert_margin_ok()


@pytest.mark.parametrize("bad_mw", [float("nan"), float("-inf"), -0.5])
def test_assert_margin_ok_rejects_bad_load(bad_mw: float) -> None:
    ledger = _ledger(PowerNetworkRecord(network_id="main", loads={"assembler": bad_mw}))
    with pytest.raises(PowerInvariantError):
        ledger.assert_margin_ok()


@pytest.mark.parametrize(
    "installed,demand",
    [(float("nan"), 1.0), (float("inf"), 1.0), (10.0, float("nan")), (10.0, -5.0), (-10.0, 5.0)],
)
def test_assert_margin_ok_rejects_bad_totals(installed: float, demand: float) -> None:
    ledger = _ledger(PowerNetworkRecord(network_id="main", installed_capacity_mw=installed, peak_demand_mw=demand))
    with pytest.raises(PowerInvariantError):
        ledger.assert_margin_ok()


def test_power_invariant_error_is_command_error() -> None:
    assert issubclass(PowerInvariantError, CommandError)


# ---------------------------------------------------------------------------
# FlowLedger queries
# ---------------------------------------------------------------------------


def _flow(*contracts: FlowContract, meters: bool = True) -> FlowLedger:
    return FlowLedger(FlowLedgerState(contracts={c.contract_id: c for c in contracts}, can_use_circuit_meters=meters))


def _supply(
    contract_id: str,
    *,
    item: str = "iron-plate",
    rate: float = 1.0,
    target: str = "bus_public",
    district: str = "bus-main",
    quota: int | None = None,
    cap: float | None = None,
    meter: bool = False,
) -> FlowContract:
    return FlowContract(
        contract_id=contract_id,
        producer_module=f"smelter-{contract_id}",
        consumer_target=target,
        item=item,
        contract_rate=rate,
        machine_capacity=rate if cap is None else cap,
        meter_enforced=meter,
        quota_limit=quota,
        district_id=district,
        direction="supply",
    )


def _consume(
    contract_id: str,
    *,
    item: str = "iron-plate",
    rate: float = 1.0,
    producer: str = "bus_public",
    district: str = "bus-main",
    cap: float | None = None,
    meter: bool = False,
) -> FlowContract:
    return FlowContract(
        contract_id=contract_id,
        producer_module=producer,
        consumer_target=f"factory-{contract_id}",
        item=item,
        contract_rate=rate,
        machine_capacity=rate if cap is None else cap,
        meter_enforced=meter,
        district_id=district,
        direction="consume",
    )


def test_supply_rate_filters_public_quota_and_district() -> None:
    ledger = _flow(
        _supply("public-a", rate=2.0),
        _supply("public-b", rate=3.0, district="bus-outpost"),
        _supply("private", rate=100.0, target="factory-1"),
        _supply("quota", rate=50.0, quota=10),
        _consume("consumer", rate=7.0),
    )
    # no district_id aggregates every district
    assert ledger.supply_rate("iron-plate") == pytest.approx(2.0 + 3.0)
    assert ledger.supply_rate("iron-plate", public_only=False) == pytest.approx(2.0 + 3.0 + 100.0)
    assert ledger.supply_rate("iron-plate", district_id="bus-main") == pytest.approx(2.0)
    assert ledger.supply_rate("iron-plate", district_id="bus-outpost") == pytest.approx(3.0)
    assert ledger.supply_rate("copper-plate") == pytest.approx(0.0)


def test_demand_rate_filters_public_and_district() -> None:
    ledger = _flow(
        _consume("public-a", rate=1.5),
        _consume("public-b", rate=2.5, district="bus-outpost"),
        _consume("private", rate=40.0, producer="smelter-x"),
        _supply("supplier", rate=9.0),
    )
    assert ledger.demand_rate("iron-plate") == pytest.approx(1.5 + 2.5)
    assert ledger.demand_rate("iron-plate", public_only=False) == pytest.approx(1.5 + 2.5 + 40.0)
    assert ledger.demand_rate("iron-plate", district_id="bus-main") == pytest.approx(1.5)
    assert ledger.demand_rate("iron-plate", district_id="bus-outpost") == pytest.approx(2.5)


def test_spare_rate_never_negative_and_uses_public_contracts() -> None:
    balanced = _flow(_supply("s", rate=5.0), _consume("c", rate=2.0))
    assert balanced.spare_rate("iron-plate") == pytest.approx(3.0)

    oversubscribed = _flow(_supply("s", rate=1.0), _consume("c", rate=4.0))
    assert oversubscribed.spare_rate("iron-plate") == pytest.approx(0.0)

    scoped = _flow(_supply("s", rate=5.0, district="bus-outpost"), _consume("c", rate=2.0))
    assert scoped.spare_rate("iron-plate") == pytest.approx(3.0)
    assert scoped.spare_rate("iron-plate", district_id="bus-outpost") == pytest.approx(5.0)
    assert scoped.spare_rate("iron-plate", district_id="bus-main") == pytest.approx(0.0)


def test_quota_contracts_lists_only_limited_contracts() -> None:
    ledger = _flow(_supply("plain", rate=1.0), _supply("quota-a", rate=1.0, quota=10), _supply("quota-b", rate=1.0, quota=0))
    assert sorted(c.contract_id for c in ledger.quota_contracts()) == ["quota-a", "quota-b"]


def test_contracts_needing_meter_threshold_edges() -> None:
    at_limit = _supply("at-limit", rate=1.0, cap=1.0 * METER_OVERCAPACITY_RATIO)
    over_limit = _supply("over-limit", rate=1.0, cap=1.2)
    enforced = _supply("enforced", rate=1.0, cap=2.0, meter=True)
    zero_rate = _supply("zero-rate", rate=0.0, cap=1.0)
    ledger = _flow(at_limit, over_limit, enforced, zero_rate)
    assert [c.contract_id for c in ledger.contracts_needing_meter()] == ["over-limit"]


def test_contracts_needing_meter_respects_circuit_capability() -> None:
    over_limit = _supply("over-limit", rate=1.0, cap=2.0)
    assert _flow(over_limit, meters=True).contracts_needing_meter() == [over_limit]
    assert _flow(over_limit, meters=False).contracts_needing_meter() == []
    # an explicit argument wins over the stored capability
    assert _flow(over_limit, meters=False).contracts_needing_meter(can_use_circuit_meters=True) == [over_limit]
    assert _flow(over_limit, meters=True).contracts_needing_meter(can_use_circuit_meters=False) == []


def test_assert_contracts_balanced_accepts_healthy_ledger() -> None:
    ledger = _flow(_supply("s", rate=5.0), _consume("c", rate=5.0), _supply("quota", rate=1.0, quota=3))
    ledger.assert_contracts_balanced()
    ledger.assert_contracts_balanced(can_use_circuit_meters=False)


def test_assert_contracts_balanced_rejects_rate_above_machine_capacity() -> None:
    ledger = _flow(_supply("s", rate=2.0, cap=1.0))
    with pytest.raises(FlowInvariantError):
        ledger.assert_contracts_balanced()


@pytest.mark.parametrize("bad_rate", [float("nan"), float("inf"), -1.0])
def test_assert_contracts_balanced_rejects_bad_rates(bad_rate: float) -> None:
    contract = _supply("s", rate=1.0)
    contract.contract_rate = bad_rate
    with pytest.raises(FlowInvariantError):
        _flow(contract).assert_contracts_balanced()

    contract = _supply("s", rate=1.0)
    contract.machine_capacity = bad_rate
    with pytest.raises(FlowInvariantError):
        _flow(contract).assert_contracts_balanced()


def test_assert_contracts_balanced_rejects_bad_quota() -> None:
    negative_delivered = _supply("s", rate=1.0, quota=5)
    negative_delivered.quota_delivered = -1
    with pytest.raises(FlowInvariantError):
        _flow(negative_delivered).assert_contracts_balanced()

    negative_limit = _supply("s", rate=1.0, quota=5)
    negative_limit.quota_limit = -1
    with pytest.raises(FlowInvariantError):
        _flow(negative_limit).assert_contracts_balanced()

    over_delivered = _supply("s", rate=1.0, quota=5)
    over_delivered.quota_delivered = 6
    with pytest.raises(FlowInvariantError):
        _flow(over_delivered).assert_contracts_balanced()


def test_assert_contracts_balanced_requires_meter_when_overcapable() -> None:
    ledger = _flow(_supply("s", rate=1.0, cap=2.0))
    with pytest.raises(FlowInvariantError):
        ledger.assert_contracts_balanced()
    ledger.assert_contracts_balanced(can_use_circuit_meters=False)


def test_assert_contracts_balanced_district_isolation() -> None:
    # supply promised in one district cannot cover demand registered in another
    ledger = _flow(_supply("s", rate=10.0, district="bus-a"), _consume("c", rate=4.0, district="bus-b"))
    with pytest.raises(FlowInvariantError):
        ledger.assert_contracts_balanced()

    same_district = _flow(_supply("s", rate=10.0, district="bus-a"), _consume("c", rate=4.0, district="bus-a"))
    same_district.assert_contracts_balanced()


def test_assert_contracts_balanced_item_isolation() -> None:
    ledger = _flow(_supply("s", rate=10.0, item="iron-plate"), _consume("c", rate=1.0, item="copper-plate"))
    with pytest.raises(FlowInvariantError):
        ledger.assert_contracts_balanced()


def test_assert_contracts_balanced_rejects_demand_over_supply() -> None:
    ledger = _flow(_supply("s", rate=1.0), _consume("c", rate=1.5))
    with pytest.raises(FlowInvariantError):
        ledger.assert_contracts_balanced()


def test_flow_invariant_error_is_command_error() -> None:
    assert issubclass(FlowInvariantError, CommandError)
