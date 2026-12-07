"""Daily bars against NSE's bhavcopy (reliability audit 2026-12-07, 1.1)."""

import io
import zipfile
from datetime import date

import pandas as pd
import pytest
from mongomock_motor import AsyncMongoMockClient

from backend.datalayer import bar_checks, bars


def _frame(rows):
    df = pd.DataFrame(rows, columns=["date", "open", "high", "low", "close", "volume"])
    df.index = pd.to_datetime(df.pop("date"))
    return df


def _nse(close, prev=None):
    return {"open": close, "high": close, "low": close, "close": close, "prev": prev or close, "volume": 1}


# Yahoo's TRENT: the 2026-06-04 bonus applied from 2026-01-01, so 12-31 -> 01-01 reads -33%.
TRENT = _frame([("2025-12-30", 4250, 4270, 4240, 4260.0, 100), ("2025-12-31", 4270, 4290, 4250, 4272.7, 100),
                ("2026-01-01", 2860, 2870, 2850, 2860.7, 150), ("2026-01-02", 2900, 2940, 2890, 2935.4, 150)])
NSE_JAN1 = {"2025-12-30": {"TRENT": _nse(4262.0)}, "2025-12-31": {"TRENT": _nse(4279.0)},
            "2026-01-01": {"TRENT": _nse(4297.4, 4279.0)}}
TRENT_MOVE = ("TRENT", "2026-01-01", 2860.7 / 4272.7 - 1, [("2025-12-30", 4260.0), ("2025-12-31", 4272.7),
                                                           ("2026-01-01", 2860.7)])


def test_a_step_nse_did_not_see_is_an_artifact_and_a_move_it_saw_is_only_flagged():
    star = ("STAR", "2024-12-06", -0.54, [("2024-12-04", 1480.0), ("2024-12-05", 1485.05), ("2024-12-06", 682.55)])
    nse = {**NSE_JAN1, "2024-12-04": {"STAR": _nse(1480.0)}, "2024-12-05": {"STAR": _nse(1485.05)},
           "2024-12-06": {"STAR": _nse(682.55, 1485.05)}}
    trent, star = bar_checks.artifacts([TRENT_MOVE, star], nse)
    assert trent["kind"] == "misdated_adjustment"
    assert trent["factor"] == pytest.approx((2860.7 / 4297.4) / (4272.7 / 4279.0), rel=1e-6)
    assert star["kind"] == "large_move" and star["factor"] is None


def test_a_single_stale_bar_is_not_an_adjustment():
    """RAYMOND 2025-03-18 in the store is a copy of 03-17 (1231.35; NSE closed 1428.3), so
    03-19 reads +15%. Scaling every older bar (the first rule did) would break them all."""
    move = ("RAYMOND", "2025-03-19", 1416.4 / 1231.35 - 1,
            [("2025-03-17", 1231.35), ("2025-03-18", 1231.35), ("2025-03-19", 1416.4)])
    nse = {"2025-03-17": {"RAYMOND": _nse(1231.35)}, "2025-03-18": {"RAYMOND": _nse(1428.3)},
           "2025-03-19": {"RAYMOND": _nse(1416.4, 1428.3)}}
    [found] = bar_checks.artifacts([move], nse)
    assert found["kind"] == "bad_bar" and found["bar"] == "2025-03-18" and found["factor"] is None


def test_a_real_split_the_store_already_adjusts_is_not_an_artifact():
    """ADANIPOWER 1:5 split, ex 2025-09-22: the store is split-adjusted (141.88 -> 170.25),
    NSE's raw closes are not (709.4 -> 170.25). The same-date ratio steps here too; NSE's own
    -76% says the step is the split. The second rule scaled every older bar by 5."""
    move = ("ADANIPOWER", "2025-09-22", 170.25 / 141.88 - 1,
            [("2025-09-18", 126.27), ("2025-09-19", 141.88), ("2025-09-22", 170.25)])
    nse = {"2025-09-18": {"ADANIPOWER": _nse(631.35)}, "2025-09-19": {"ADANIPOWER": _nse(709.4)},
           "2025-09-22": {"ADANIPOWER": _nse(170.25, 709.4)}}
    assert bar_checks.artifacts([move], nse)[0]["kind"] == "large_move"


def test_a_session_missing_from_the_store_is_not_an_artifact():
    """SILVERCASE: the store has no bar for the Sunday budget session 2026-02-01, so its 02-02
    move spans two sessions; NSE's previous-close field is the 02-01 close."""
    move = ("SILVERCASE", "2026-02-02", 23.76 / 31.48 - 1,
            [("2026-01-29", 37.8), ("2026-01-30", 31.48), ("2026-02-02", 23.76)])
    nse = {"2026-01-29": {"SILVERCASE": _nse(37.8)}, "2026-01-30": {"SILVERCASE": _nse(31.48)},
           "2026-02-02": {"SILVERCASE": _nse(23.76, 26.8)}}
    assert bar_checks.artifacts([move], nse)[0]["kind"] == "large_move"


def test_apply_scales_bars_before_the_day_only_while_the_frame_shows_the_raw_jump():
    fix = bar_checks.artifacts([TRENT_MOVE], NSE_JAN1)[0]
    fixed = bar_checks.apply(TRENT, [fix])
    assert fixed["close"].iat[2] / fixed["close"].iat[1] - 1 == pytest.approx(4297.4 / 4279.0 - 1, abs=1e-6)
    assert fixed["close"].iat[3] == TRENT["close"].iat[3] and fixed["volume"].iat[1] > TRENT["volume"].iat[1]
    # A frame that no longer shows the jump (Yahoo fixed it, or the broker's frame) is left alone.
    assert bar_checks.apply(fixed, [fix]).equals(fixed)


async def test_check_corrects_the_store_and_write_keeps_it_corrected_after_a_re_download(monkeypatch):
    db = AsyncMongoMockClient()["test_db"]
    await bars.write(db, "TRENT", TRENT)
    monkeypatch.setattr(bar_checks, "fetch", lambda day: _async(NSE_JAN1.get(day.isoformat())))

    result = await bar_checks.check(db, date(2025, 12, 1))
    assert result["corrected"] == ["TRENT:2026-01-01"]
    closes = {b["date"]: b["close"] async for b in db[bars.BARS].find({"symbol": "TRENT"})}
    assert closes["2026-01-01"] / closes["2025-12-31"] - 1 == pytest.approx(4297.4 / 4279.0 - 1, abs=1e-6)
    assert (await bar_checks.check(db, date(2025, 12, 1)))["corrected"] == []  # idempotent

    # The weekly full re-download brings Yahoo's raw frame back; write re-applies the fix.
    await bars.write(db, "TRENT", TRENT, (await bar_checks.corrections(db))["TRENT"])
    again = {b["date"]: b["close"] async for b in db[bars.BARS].find({"symbol": "TRENT"})}
    assert again == pytest.approx(closes)


async def test_write_drops_bars_on_nse_holidays():
    db = AsyncMongoMockClient()["test_db"]
    frame = _frame([("2026-01-14", 1, 1, 1, 1, 1), ("2026-01-15", 1, 1, 1, 1, 1), ("2026-01-16", 1, 1, 1, 1, 1)])
    await bars.write(db, "RELIANCE", frame)
    assert sorted(await db[bars.BARS].distinct("date")) == ["2026-01-14", "2026-01-16"]


def test_parse_reads_eq_and_be_rows():
    header = "TradDt,SctySrs,TckrSymb,OpnPric,HghPric,LwPric,ClsPric,PrvsClsgPric,TtlTradgVol\n"
    body = ("2026-12-04,EQ,ITC,1,2,0.5,1.5,1.4,10\n2026-12-04,GB,SGB,1,1,1,1,1,1\n"
            "2026-12-04,BE,IDEA,8,8,8,8,8,5\n")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("x.csv", header + body)
    got = bar_checks.parse(buf.getvalue())
    assert set(got) == {"ITC", "IDEA"} and got["ITC"]["prev"] == 1.4 and got["ITC"]["volume"] == 10


async def _async(value):
    return value
