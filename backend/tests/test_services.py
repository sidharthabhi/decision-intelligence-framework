"""Unit tests for the pure business-logic layer (no HTTP, no DB)."""
import pytest

from app.services.confidence import CONFIDENCE_FLOOR, calculate_confidence
from app.services.scoring import _HANDLERS, _compute, calculate_score
from app.services.suggestion import generate_suggestion
from app.services.trend import analyze_trend
from app.services.weights import BUSINESS_CONFIG, get_roles
from app.utils.security import (
    create_access_token,
    decode_token,
    get_password_hash,
    verify_password,
)


def hist(*scores):
    return [{"month": f"2026-{i + 1:02d}", "score": s} for i, s in enumerate(scores)]


# ── weights.py integrity ─────────────────────────────────────────────────────

@pytest.mark.parametrize("btype,role", [(b, r) for b, rs in BUSINESS_CONFIG.items() for r in rs])
def test_role_config_is_consistent(btype, role):
    cfg = BUSINESS_CONFIG[btype][role]
    assert sum(cfg["weights"].values()) == pytest.approx(1.0)
    assert all(k in _HANDLERS for k in cfg["weights"]), "every weight needs a scoring handler"
    derived = {"attendance_pct", "sales_target_pct"}
    for col in cfg["red_flags"]:
        assert col in cfg["columns"] or col in derived, f"red flag '{col}' has no source column"


class _Spy(dict):
    """Metrics dict that records which columns the scoring reads."""

    def __init__(self):
        super().__init__()
        self.read = set()

    def get(self, key, default=None):
        self.read.add(key)
        return default


@pytest.mark.parametrize("btype,role", [(b, r) for b, rs in BUSINESS_CONFIG.items() for r in rs])
def test_every_weight_reads_a_column_that_is_in_the_template(btype, role):
    """Regression: 13 roles had a weight whose column was not in their template,
    so everybody got the same fixed score for it."""
    cfg = BUSINESS_CONFIG[btype][role]
    for key in cfg["weights"]:
        spy = _Spy()
        _compute(key, spy, cfg)
        assert spy.read and spy.read <= set(cfg["columns"]), (key, spy.read)


def test_damaged_items_lower_a_pickers_score():
    m = {"days_present": 26, "days_assigned": 26, "manager_rating": 5,
         "picking_accuracy_pct": 100, "productivity_score": 100, "damaged_items": 0}
    clean = calculate_score(m, "warehouse", "picker_packer")[0]
    damaged = calculate_score({**m, "damaged_items": 2}, "warehouse", "picker_packer")[0]
    assert clean == 100.0 and damaged == 92.5      # 2 × 15 points × 25% weight


def test_every_business_type_has_roles():
    assert len(BUSINESS_CONFIG) == 7
    assert all(get_roles(b) for b in BUSINESS_CONFIG)


# ── scoring ──────────────────────────────────────────────────────────────────

def test_perfect_attendant_scores_high():
    m = {"days_present": 26, "days_assigned": 26, "manager_rating": 5,
         "fuel_complaints": 0, "safety_violations": 0, "customer_complaints": 0}
    score, breakdown, zero, flags = calculate_score(m, "petrol_bunk", "fuel_attendant")
    assert score == 100.0
    assert zero is None and flags == []
    assert set(breakdown) == set(BUSINESS_CONFIG["petrol_bunk"]["fuel_attendant"]["weights"])


def test_zero_tolerance_forces_zero_score():
    m = {"days_present": 26, "days_assigned": 26, "manager_rating": 5, "safety_violations": 1}
    score, _, zero, flags = calculate_score(m, "petrol_bunk", "fuel_attendant")
    assert score == 0.0
    assert zero["metric"] == "safety_violations"
    assert flags and flags[0].startswith("ZERO TOLERANCE")


def test_low_attendance_raises_red_flag():
    m = {"days_present": 15, "days_assigned": 26, "manager_rating": 4}
    _, _, _, flags = calculate_score(m, "petrol_bunk", "fuel_attendant")
    assert any("Attendance" in f for f in flags)


def test_sales_below_target_raises_red_flag():
    m = {"days_present": 26, "days_assigned": 26, "manager_rating": 4,
         "sales_target": 100000, "sales_achieved": 40000}
    _, _, _, flags = calculate_score(m, "retail_store", "sales_associate")
    assert any("Sales Target Pct" in f for f in flags)


def test_unknown_role_falls_back_to_attendance_and_rating():
    m = {"days_present": 26, "days_assigned": 26, "manager_rating": 5}
    score, breakdown, _, _ = calculate_score(m, "petrol_bunk", "astronaut")
    assert score == 100.0 and breakdown == {}


# ── trend ────────────────────────────────────────────────────────────────────

def test_trend_needs_three_months():
    t = analyze_trend(hist(80, 82))
    assert t["trend"] == "Insufficient Data" and t["months_needed"] == 1


def test_trend_improving():
    assert analyze_trend(hist(80, 84, 88, 92))["trend"] == "Improving"


def test_trend_declining():
    assert analyze_trend(hist(92, 88, 84, 80))["trend"] == "Declining"


def test_trend_flat_is_stable():
    assert analyze_trend(hist(85, 85.5, 85, 85.2))["trend"] == "Stable"


def test_four_months_with_moderate_swing_still_gets_a_trend():
    """Regression: v2.0's 15% recent-volatility cut-off blocked Hike suggestions
    for employees with ~4 months of data."""
    t = analyze_trend(hist(75, 76, 72, 85))   # recent swing ~16.7%
    assert t["trend"] == "Improving"


def test_wild_swings_are_insufficient_data():
    assert analyze_trend(hist(40, 95, 35, 90))["trend"] == "Insufficient Data"


# ── confidence ───────────────────────────────────────────────────────────────

def test_confidence_full_when_data_complete():
    c = calculate_confidence(6, {"a": 1}, ["a"], volatility=2, red_flags=[])
    assert c["confidence_score"] == 100.0


def test_confidence_floor():
    c = calculate_confidence(1, {}, ["a", "b", "c", "d", "e"], volatility=40, red_flags=["x"])
    assert c["confidence_score"] == CONFIDENCE_FLOOR and c["floor_applied"]


# ── suggestion matrix ────────────────────────────────────────────────────────

@pytest.mark.parametrize("score,trend,expected", [
    (90, "Improving", "Hike"),
    (90, "Stable", "Retain"),
    (75, "Improving", "Retain"),
    (75, "Declining", "Under Review"),
    (60, "Improving", "Under Review"),
])
def test_suggestion_matrix(score, trend, expected):
    assert generate_suggestion(score, trend, [], None, 4)["suggestion"] == expected


def test_falling_high_score_is_not_praised():
    s = generate_suggestion(86, "Declining", [], None, 4)
    assert s["suggestion"] == "Retain" and "falling" in s["explanation_short"]


def test_red_flags_override_high_score():
    s = generate_suggestion(95, "Improving", ["Attendance low"], None, 4)
    assert s["suggestion"] == "Under Review" and s["auto_triggered"] == "red_flag"


# ── security ─────────────────────────────────────────────────────────────────

def test_password_hash_roundtrip():
    h = get_password_hash("SecurePass123!")
    assert verify_password("SecurePass123!", h)
    assert not verify_password("wrong", h)


def test_passlib_era_hash_still_verifies():
    """v2.0 hashed with passlib's bcrypt; those $2b$ hashes must keep working."""
    import bcrypt
    legacy = bcrypt.hashpw(b"SecurePass123!", bcrypt.gensalt(rounds=12)).decode()
    assert verify_password("SecurePass123!", legacy)


def test_token_roundtrip_and_tamper():
    tok = create_access_token({"sub": "7", "sid": "s1"})
    assert decode_token(tok)["sub"] == "7"
    assert decode_token(tok[:-2] + "xx") is None
