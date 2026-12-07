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


# Yahoo's TRENT: the 2026-06-04 bonus applied from 2026-01-01, so 12-31 -> 01-01 reads -33%.
TRENT = _frame([("2025-12-31", 4270, 4290, 4250, 4272.7, 100), ("2026-01-01", 2860, 2870, 2850, 2860.7, 150),
                ("2026-01-02", 2900, 2940, 2890, 2935.4, 150)])
NSE_JAN1 = {"2026-01-01": {"TRENT": {"open": 4280, "high": 4300, "low": 4260, "close": 4297.4, "prev": 4279.0,
                                     "volume": 100}}}


def test_a_move_nse_did_not_see_is_an_artifact_and_one_it_saw_is_only_flagged():
    found = bar_checks.artifacts([("TRENT", "2026-01-01", -0.330), ("STAR", "2024-12-06", -0.540)],
                                 {**NSE_JAN1, "2024-12-06": {"STAR": {"open": 700, "high": 1, "low": 1,
                                                                      "close": 682.55, "prev": 1485.05, "volume": 1}}})
    trent, star = found
    assert trent["kind"] == "misdated_adjustment" and trent["factor"] == pytest.approx(0.67 / (1 + 0.004302), rel=1e-3)
    assert star["kind"] == "large_move" and star["factor"] is None


def test_apply_scales_bars_before_the_day_only_while_the_frame_shows_the_raw_jump():
    fix = bar_checks.artifacts([("TRENT", "2026-01-01", 2860.7 / 4272.7 - 1)], NSE_JAN1)[0]
    fixed = bar_checks.apply(TRENT, [fix])
    assert fixed["close"].iat[1] / fixed["close"].iat[0] - 1 == pytest.approx(4297.4 / 4279.0 - 1, abs=1e-6)
    assert fixed["close"].iat[2] == TRENT["close"].iat[2] and fixed["volume"].iat[0] > TRENT["volume"].iat[0]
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
