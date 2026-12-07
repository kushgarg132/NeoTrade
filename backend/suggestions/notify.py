"""The exit line for an app-placed position, plus `is_admin`. Sending is
`backend/alerts.py`'s job."""


async def is_admin(db, user_id: str) -> bool:
    user = await db["users"].find_one({"id": user_id}, {"role": 1})
    return bool(user) and user.get("role") == "admin"


def _money(value) -> str:
    return "—" if value is None else f"₹{value:,.2f}"


def exit_line(c: dict) -> str:
    return f"{c['reason']} at {_money(c['price'])} · bought {_money(c['entry_price'])} · gross {_money(c['gross_pnl'])}"
