import pytest

from gis.services.market_data.algospecial_backfill_orchestrator import (
    AlgoSpecialBackfillOrchestrator,
)


def test_build_windows_exact_multiple():
    windows = AlgoSpecialBackfillOrchestrator.build_windows(
        "2024-10-21", "2024-12-21", 31
    )
    assert len(windows) == 2
    assert windows[0] == ("2024-10-21", "2024-11-20")
    assert windows[1] == ("2024-11-21", "2024-12-21")


def test_build_windows_with_final_partial_batch():
    windows = AlgoSpecialBackfillOrchestrator.build_windows(
        "2024-10-21", "2024-11-25", 31
    )
    assert windows == [
        ("2024-10-21", "2024-11-20"),
        ("2024-11-21", "2024-11-25"),
    ]


def test_build_windows_rejects_reversed_range():
    with pytest.raises(ValueError, match="on or after"):
        AlgoSpecialBackfillOrchestrator.build_windows(
            "2024-11-01", "2024-10-01", 31
        )


def test_build_windows_rejects_invalid_batch_size():
    with pytest.raises(ValueError, match="at least 1"):
        AlgoSpecialBackfillOrchestrator.build_windows(
            "2024-10-21", "2024-10-22", 0
        )
