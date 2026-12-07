"""Booking an order: on paper at a fresh mark (`fill_on_paper`), or live with the
user's broker (`execute_live_order`). Used by the autopilot, the factor book and chat.
Costs, the ledger and the trade lifecycle are shared with every other fill.
"""

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from typing import Optional

from backend.core.models import Fill, Order, Side
from backend.engine.execution.live_order_store import LiveOrderStore
from backend.engine.execution.costs import fill_costs
from backend.engine.persistence import LedgerStore
from backend.engine.portfolio import Portfolio

logger = logging.getLogger(__name__)

# How long a live order waits for the broker to fill a MARKET order:
# one status check a second.
LIVE_FILL_CHECKS = 5


async def execute_suggestion(
    suggestion: dict, ledger: LedgerStore, price: float, now: Optional[datetime] = None,
    strategy_name: Optional[str] = None,
) -> Order:
    now = now or datetime.now(timezone.utc)
    side = Side(suggestion["side"])
    is_option = suggestion.get("option_contract") is not None
    product = "NRML" if is_option else ("MIS" if suggestion["mode"] == "INTRADAY" else "CNC")
    quantity = suggestion["quantity"]

    order = Order(
        id=str(uuid.uuid4()), symbol=suggestion["symbol"], side=side, quantity=quantity,
        order_type="MARKET", limit_price=None, product=product,
        strategy_name=strategy_name or suggestion.get("strategy"), suggestion_id=suggestion.get("id"),
        context={k: suggestion[k] for k in ("strength", "reason_codes", "score") if k in suggestion} or None,
    )
    return await fill_on_paper(ledger, order, price, now, is_option=is_option)


async def fill_on_paper(
    ledger: LedgerStore, order: Order, price: float, now: datetime, is_option: bool = False,
) -> Order:
    """Records `order` and fills it in full at `price` moved against the trader by the study's slippage
    (lab/assumptions.py DEFAULT, 10 bps a side: a market order pays the spread), with the same charges and
    ledger bookkeeping as an engine fill. Paper used to fill at the bare mark, flattering every paper
    record next to the backtests that judge it. Option premiums keep the mark. A delivery (CNC) sell
    above the long held is refused: a cash account cannot short."""
    from backend.lab.assumptions import DEFAULT, fill_price

    if order.product == "CNC" and order.side == Side.SELL:
        held = (await ledger.get_open_positions()).get(order.symbol)
        if held is None or held.quantity < order.quantity:
            raise ValueError(f"sell {order.quantity:g} {order.symbol}: only {held.quantity if held else 0:g} held")
    await ledger.record_order(order)
    if not is_option:
        price = round(fill_price(price, order.side, DEFAULT), 2)
    costs = fill_costs(price, order.quantity, order.side, order.product, is_option)
    fill = Fill(
        order_id=order.id, symbol=order.symbol, side=order.side, quantity=order.quantity, price=price,
        timestamp=now, costs=costs,
    )
    await _book(ledger, fill)
    return order


async def _book(ledger: LedgerStore, fill: Fill) -> None:
    portfolio = Portfolio()
    portfolio.positions = await ledger.get_open_positions()
    quantity_before = portfolio.positions[fill.symbol].quantity if fill.symbol in portfolio.positions else 0.0
    portfolio.apply(fill)

    await ledger.on_fill(fill, quantity_before, portfolio.positions[fill.symbol])
    await ledger.snapshot_positions(portfolio.positions)


async def execute_live_order(
    order: Order, ledger: LedgerStore, adapter, orders: LiveOrderStore,
    strategy_name: str = "", reason: Optional[str] = None,
    role: str = "mine", owner: Optional[str] = None,
) -> tuple[Order, str, float]:
    """Places `order` with the user's broker as a real MARKET order, checks
    its status for up to LIVE_FILL_CHECKS seconds, and books whatever filled
    as a live fill at the broker's own average price. Shared by an option
    proposal approved live and an order confirmed from the chat."""
    broker_order_id = await adapter.place_order(order)
    # From here the broker has the order: a failed write below must not read
    # as "not placed" -- the caller would re-arm the button and a second tap
    # would send a second real order. Log it loudly and carry on.
    try:
        await ledger.record_order(order)
        # role + ledger let the reconciler (engine/reconcile.py) ask this
        # order's own broker later and book a late fill to the right ledger.
        await orders.record_submitted(
            order_id=order.id, broker_order_id=broker_order_id, user_id=owner or ledger.user_id.split(":")[0],  # the person, not the ledger
            strategy_name=strategy_name, symbol=order.symbol, side=order.side, reason=reason,
            role=role, ledger_user=ledger.user_id, product=order.product, option=order.contract is not None,
        )
    except Exception as exc:
        logger.error("live order %s placed as %s but not recorded: %s", order.id, broker_order_id, exc)

    status = None
    for check in range(LIVE_FILL_CHECKS):
        try:
            status = await adapter.get_order_status(broker_order_id)
        except Exception as exc:
            logger.warning("approve-live: status of %s failed: %s", broker_order_id, exc)
        if status is not None and status.status in ("FILLED", "REJECTED", "CANCELLED"):
            break
        if check < LIVE_FILL_CHECKS - 1:
            await asyncio.sleep(1)
    if status is None:
        return order, "SUBMITTED", 0.0

    try:
        # The reconciler may have seen this fill while we waited; then it booked it.
        claimed = await orders.claim({"_id": order.id, "filled_quantity": 0.0, "status": "SUBMITTED"},
                                     status.status, status.filled_quantity, status.average_price)
        if not claimed and await orders.collection.find_one({"_id": order.id}) is None:
            claimed = True  # never recorded (logged above): nothing else can book it
        if claimed and status.filled_quantity > 0:
            await _book(ledger, Fill(
                order_id=order.id, symbol=order.symbol, side=order.side, quantity=status.filled_quantity,
                price=status.average_price, timestamp=datetime.now(timezone.utc), venue="live",
                costs=fill_costs(status.average_price, status.filled_quantity, order.side, order.product,
                                 order.contract is not None),
            ))
    except Exception as exc:
        logger.error("live order %s (%s) filled %s but not booked: %s",
                     order.id, broker_order_id, status.filled_quantity, exc)
    return order, status.status, status.filled_quantity
