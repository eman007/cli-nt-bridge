"""simaccount — create and edit NT8 simulation accounts OFFLINE (NinjaTrader must be closed).

WHY OFFLINE
-----------
NT8 keeps its accounts in `db/NinjaTrader.sqlite` (table `Accounts`, balances in `AccountItems`).
A running NT8 holds them in memory and writes them back at shutdown, so an edit made while it runs
is lost. Even NT8's own "Add Simulation Account..." dialog says a new account needs "a disconnect
and reconnect ... to make the account change effective", so there is no live path that avoids a
reconnect or restart. Making the change while NT8 is closed and picking it up at the next start is
the only deterministic path. It uses no NT8 internals: the GUI code is Agile-encrypted, so the exact
in-process sequence is unknown.

WHAT A ROW LOOKS LIKE
---------------------
Every field is copied from rows NT8 itself created (8.1.9.1): Provider=15 (Simulator),
Denomination=7 (UsDollar), ForexLotSize=1000, delays 40/30 ms, AccountStatus=1, MarginMultiplier=1,
LiquidationState=4. The starting balance is `SimulatorInitialCash`, which is also what NT8's
account Reset restores. `Commission` is a template NAME: exactly the stem of
`templates/Commission/<name>.xml`, case included (NT8 matches it case-sensitively).
New accounts get the same AccountItems set as the newest existing sim account (31 rows on 8.1.9.1),
zero except CashValue and NetLiquidation, which start at the initial cash.

HOW A WRITE IS DONE
-------------------
1. Validate and plan on a read-only connection (this is also what --dry-run prints).
2. Open the write connection and `BEGIN IMMEDIATE`, which takes the DB's write lock.
3. Re-run `ensure_closed()` while holding that lock. NT8 Guard / the overwatch can relaunch NT8 at
   any moment, so the check made before step 1 is not enough on its own.
4. Copy the DB file from inside the lock, so the copy is consistent:
   `db/NinjaTrader.sqlite.bak-simaccount-<stamp>`.
5. Re-plan inside the transaction, write, and commit. Any failure rolls the whole thing back.
"""
from __future__ import annotations

import math
import re
import shutil
import sqlite3
import time
from pathlib import Path
from typing import Callable

from nt8bridge import restart

SIM_PROVIDER = 15
USD = 7
CASH_VALUE = 1           # AccountItem.CashValue
NET_LIQUIDATION = 15     # AccountItem.NetLiquidation
DEFAULT_ITEM_TYPES = list(range(31))  # AccountItem 0..30 on 8.1.9.1
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,63}$")
NONE_WORDS = {"none", "null"}
PROTECTED = {"backtest"}  # Provider 15, but it is the Strategy Analyzer's account, not a sim account
# The 8.1.9.1 Accounts columns this module writes. A different set means a different NT8 schema:
# refuse rather than insert a row NT8 may not expect.
ACCOUNT_COLUMNS = (
    "Id", "Denomination", "ForexLotSize", "Name", "Provider", "SimulatorDelayExchange",
    "SimulatorDelayInternet", "SimulatorInitialCash", "Commission", "DisplayName", "Fcm", "Risk",
    "MinimumCashValue", "PrimaryUser", "AccountStatus", "LossLimit", "Fee", "MarginMultiplier",
    "MaxOrderSize", "MaxPositionSize", "Data", "LiquidationState")


class SimAccountError(Exception):
    pass


class NT8RunningError(SimAccountError):
    """NinjaTrader is (or may be) running, so nothing was written."""


def ensure_nt8_closed() -> None:
    """The default guard for every write. Raises NT8RunningError unless the process list was read
    AND NinjaTrader.exe is not in it. It runs while the DB write lock is held."""
    listed, detail = restart.process_listed()
    if listed is False:
        return
    raise NT8RunningError(
        ("NinjaTrader is running" if listed else "could not read the process list, so NinjaTrader "
         "may be running") + f" [{detail}] — close NinjaTrader (and pause NT8 Guard so it does not "
        "relaunch it), then re-run")


def db_path(root: Path) -> Path:
    return Path(root) / "db" / "NinjaTrader.sqlite"


def commission_dir(root: Path) -> Path:
    return Path(root) / "templates" / "Commission"


def dotnet_ticks(unix_seconds: float) -> int:
    """DateTime.Ticks (UTC) for a unix time: the unit of AccountItems.TimeUtc."""
    return int(unix_seconds * 10_000_000) + 621355968000000000


def _check_cash(cash) -> float:
    if cash is None or not math.isfinite(cash) or cash <= 0:
        raise SimAccountError(f"starting cash must be a finite number > 0 (got {cash})")
    return float(cash)


def backup_path(root: Path, stamp: str | None = None) -> Path:
    if stamp is None:
        t = time.time()
        stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(t)) + f"-{int(t % 1 * 1e6):06d}"
    src = db_path(root)
    dst = src.with_name(f"{src.name}.bak-simaccount-{stamp}")
    if dst.exists():
        raise SimAccountError(f"backup {dst} already exists; not overwriting it")
    return dst


def _backup_locked(root: Path, dst: Path) -> Path:
    """Copy the DB file while the caller holds BEGIN IMMEDIATE and has already read the DB.

    Not `Connection.backup()`: SQLite answers SQLITE_LOCKED when the source connection holds a write
    transaction, and CPython's backup loop retries that forever (it hung here). Holding the RESERVED
    lock means no other connection can write, and the first read has rolled back any hot journal,
    so the file on disk is a consistent snapshot. SQLite's Windows lock bytes sit at the 1 GB offset,
    past the end of NT8's ~25 MB file, so a plain copy can read every page.
    """
    shutil.copyfile(db_path(root), dst)
    return dst


def _connect_ro(root: Path) -> sqlite3.Connection:
    p = db_path(root)
    if not p.exists():
        raise SimAccountError(f"NT8 database not found: {p}")
    return sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True)  # percent-encodes # ? %


def _check_schema(con: sqlite3.Connection) -> None:
    cols = tuple(r[1] for r in con.execute("pragma table_info(Accounts)"))
    if cols != ACCOUNT_COLUMNS:
        raise SimAccountError("NT8's Accounts table differs from the 8.1.9.1 layout this tool was "
                              f"built against; refusing to write. Columns: {list(cols)}")


def _locked_write(root: Path, ensure_closed: Callable[[], None], apply, stamp: str | None):
    """BEGIN IMMEDIATE -> ensure_closed() -> backup -> apply(con) -> COMMIT. Returns (backup, result)."""
    dst = backup_path(root, stamp)
    con = sqlite3.connect(db_path(root), isolation_level=None, timeout=5)
    try:
        con.execute("BEGIN IMMEDIATE")
        ensure_closed()
        _check_schema(con)            # also the first read: rolls back any hot journal
        mode = con.execute("pragma journal_mode").fetchone()[0].lower()
        if mode == "wal":  # committed pages could sit in -wal; a copy of the main file would be stale
            raise SimAccountError("NT8's database is in WAL mode; this tool's backup assumes a "
                                  "rollback journal. Refusing to write.")
        _backup_locked(root, dst)
        result = apply(con)
        con.execute("COMMIT")
        return dst, result
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def list_sim_accounts(root: Path) -> list[dict]:
    con = _connect_ro(root)
    try:
        rows = con.execute(
            "select a.Id, a.Name, a.DisplayName, a.SimulatorInitialCash, a.Commission, i.Value "
            "from Accounts a left join AccountItems i "
            "  on i.Account = a.Id and i.ItemType = ? and i.Currency = a.Denomination "
            "where a.Provider = ? order by a.Id", (CASH_VALUE, SIM_PROVIDER)).fetchall()
    finally:
        con.close()
    return [{"id": r[0], "name": r[1], "displayName": r[2], "initialCash": r[3],
             "commission": r[4], "cashValue": r[5], "builtIn": r[1].lower() in PROTECTED}
            for r in rows]


def _resolve_commission(root: Path, con: sqlite3.Connection, commission: str | None) -> str | None:
    if commission is None:  # what NT8 gives a new sim account: copy Sim101's
        row = con.execute("select Commission from Accounts where Name = 'Sim101' and Provider = ?",
                          (SIM_PROVIDER,)).fetchone()
        return row[0] if row else None
    if commission.strip().lower() in NONE_WORDS:
        return None
    have = sorted(p.stem for p in commission_dir(root).glob("*.xml"))
    if commission in have:  # exact, case-sensitive: the stored name must equal NT8's template name
        return commission
    near = [h for h in have if h.lower() == commission.lower()]
    hint = f" Did you mean '{near[0]}'? Names are case-sensitive." if near else ""
    raise SimAccountError(f"no commission template '{commission}' in {commission_dir(root)}.{hint} "
                          f"Have: {have}")


def _plan_add(root, con, name, cash, commission, display_name) -> dict:
    clash = con.execute("select Name from Accounts where lower(Name) = lower(?)", (name,)).fetchone()
    if clash:
        raise SimAccountError(f"an account named '{clash[0]}' already exists")
    comm = _resolve_commission(root, con, commission)
    new_id = con.execute("select coalesce(max(Id), -1) from Accounts").fetchone()[0] + 1
    # Mirror the item set of the newest sim account so the row looks like one NT8 made.
    newest = con.execute("select max(Id) from Accounts where Provider = ? and lower(Name) <> 'backtest'",
                         (SIM_PROVIDER,)).fetchone()[0]
    types = [t for (t,) in con.execute(
        "select distinct ItemType from AccountItems where Account = ? order by ItemType",
        (newest,))] if newest is not None else []
    return {"id": new_id, "name": name, "displayName": display_name or name, "initialCash": cash,
            "commission": comm, "itemTypes": types or DEFAULT_ITEM_TYPES}


def add_sim_account(root: Path, name: str, cash: float, commission: str | None = None,
                    display_name: str | None = None, dry_run: bool = False,
                    ensure_closed: Callable[[], None] = ensure_nt8_closed, stamp: str | None = None) -> dict:
    """Create a sim account. Writes only if `dry_run` is False; `ensure_closed` (default: the real
    process check) runs while the DB write lock is held and raises NT8RunningError if NinjaTrader
    is running."""
    if not NAME_RE.match(name or ""):
        raise SimAccountError(f"invalid account name '{name}': letters, digits, _ . - only, "
                              "starting with a letter or digit, max 64")
    cash = _check_cash(cash)
    if display_name is not None and not display_name.strip():
        raise SimAccountError("--display-name must not be empty")

    def shape(plan, backup):
        out = {k: v for k, v in plan.items() if k != "itemTypes"}
        return {**out, "accountItems": len(plan["itemTypes"]), "dryRun": dry_run, "backup": backup}

    con = _connect_ro(root)
    try:
        _check_schema(con)
        plan = _plan_add(root, con, name, cash, commission, display_name)
    finally:
        con.close()
    if dry_run:
        return shape(plan, None)

    def apply(wcon):
        p = _plan_add(root, wcon, name, cash, commission, display_name)  # re-plan under the lock
        now = dotnet_ticks(time.time())
        wcon.execute(
            "insert into Accounts (Id, Denomination, ForexLotSize, Name, Provider, "
            "SimulatorDelayExchange, SimulatorDelayInternet, SimulatorInitialCash, Commission, "
            "DisplayName, Fcm, Risk, MinimumCashValue, PrimaryUser, AccountStatus, LossLimit, Fee, "
            "MarginMultiplier, MaxOrderSize, MaxPositionSize, Data, LiquidationState) "
            "values (?, ?, 1000, ?, ?, 40, 30, ?, ?, ?, '', NULL, 0.0, -1, 1, 0.0, NULL, 1.0, 0, 0, NULL, 4)",
            (p["id"], USD, p["name"], SIM_PROVIDER, cash, p["commission"], p["displayName"]))
        wcon.executemany(
            "insert into AccountItems (Account, Currency, ItemType, Value, TimeUtc) values (?, ?, ?, ?, ?)",
            [(p["id"], USD, t, cash if t in (CASH_VALUE, NET_LIQUIDATION) else 0.0, now)
             for t in p["itemTypes"]])
        return p

    backup, plan = _locked_write(root, ensure_closed, apply, stamp)
    return shape(plan, str(backup))


def _plan_set(root, con, name, cash, commission, display_name) -> tuple[int, dict]:
    if name.lower() in PROTECTED:
        raise SimAccountError(f"'{name}' is NT8's built-in Strategy Analyzer account; not editing it")
    row = con.execute("select Id, Provider, SimulatorInitialCash, Commission, DisplayName "
                      "from Accounts where Name = ?", (name,)).fetchone()
    if not row:
        raise SimAccountError(f"no account named '{name}' (names are case-sensitive)")
    acct_id, provider, cur_cash, cur_comm, cur_disp = row
    if provider != SIM_PROVIDER:
        raise SimAccountError(f"'{name}' is not a simulation account (Provider={provider})")
    changes: dict[str, list] = {}
    if cash is not None and cash != cur_cash:
        changes["SimulatorInitialCash"] = [cur_cash, cash]
    if commission is not None:
        new_comm = _resolve_commission(root, con, commission)
        if new_comm != cur_comm:
            changes["Commission"] = [cur_comm, new_comm]
    if display_name is not None and display_name != cur_disp:
        changes["DisplayName"] = [cur_disp, display_name]
    return acct_id, changes


def set_sim_account(root: Path, name: str, cash: float | None = None, commission: str | None = None,
                    display_name: str | None = None, dry_run: bool = False,
                    ensure_closed: Callable[[], None] = ensure_nt8_closed, stamp: str | None = None) -> dict:
    """Change the starting balance / commission template / display name of an existing sim account.

    `cash` changes SimulatorInitialCash only, and NT8 applies it at the account's next Reset. The
    current CashValue is left alone so trade history and balance stay consistent.
    """
    if cash is None and commission is None and display_name is None:
        raise SimAccountError("nothing to change: pass --cash, --commission or --display-name")
    if cash is not None:
        cash = _check_cash(cash)
    if display_name is not None and not display_name.strip():
        raise SimAccountError("--display-name must not be empty")
    con = _connect_ro(root)
    try:
        acct_id, changes = _plan_set(root, con, name, cash, commission, display_name)
    finally:
        con.close()
    result = {"id": acct_id, "name": name, "changed": changes, "dryRun": dry_run, "backup": None}
    if dry_run or not changes:
        return result

    def apply(wcon):
        aid, ch = _plan_set(root, wcon, name, cash, commission, display_name)
        for col, (_, new) in ch.items():  # col is one of the three literal keys set in _plan_set
            wcon.execute(f"update Accounts set {col} = ? where Id = ?", (new, aid))
        return ch

    backup, changes = _locked_write(root, ensure_closed, apply, stamp)
    return {**result, "changed": changes, "backup": str(backup)}
