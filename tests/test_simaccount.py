import json
import sqlite3
from pathlib import Path

import pytest

from nt8bridge import cli
from nt8bridge import simaccount as sa

# The two tables simaccount touches, verbatim from NT8 8.1.9.1's NinjaTrader.sqlite.
SCHEMA = """
CREATE TABLE Accounts (
    Id integer not null primary key, Denomination integer, ForexLotSize integer, Name text,
    Provider integer, SimulatorDelayExchange integer, SimulatorDelayInternet integer,
    SimulatorInitialCash real, Commission text, DisplayName text(250), Fcm text, Risk text,
    MinimumCashValue real, PrimaryUser integer, AccountStatus int, LossLimit real, Fee text(50),
    MarginMultiplier real, MaxOrderSize int, MaxPositionSize int, Data blob, LiquidationState int);
CREATE TABLE AccountItems (
    Account integer not null references Accounts on delete cascade, Currency integer,
    ItemType integer, Value real, TimeUtc integer, primary key (Account, ItemType, Currency));
"""


def _row(id_, name, provider, cash=100000.0, commission="NinjaTrader Brokerage Lifetime"):
    return (id_, 7, 1000, name, provider, 40, 30, cash, commission, name, "", None,
            0.0, -1, 1, 0.0, None, 1.0, 0, 0, None, 4)


@pytest.fixture(autouse=True)
def nt8_closed(monkeypatch):
    """The library's default guard reads the real process list; NT8 runs on dev boxes. Tests that
    need NT8 'running' override this (or pass their own ensure_closed)."""
    monkeypatch.setattr(sa.restart, "process_listed", lambda: (False, "stub"))


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / "db").mkdir()
    con = sqlite3.connect(tmp_path / "db" / "NinjaTrader.sqlite")
    con.executescript(SCHEMA)
    con.executemany("insert into Accounts values (" + ",".join("?" * 22) + ")", [
        _row(0, "Backtest", 15),
        _row(2, "Sim101", 15),
        _row(3, "PROP123", 50, commission=None),
        _row(9, "SimOld", 15, cash=50000.0),
    ])
    # Sim101 carries 31 items like a real account; CashValue has drifted from the initial cash.
    con.executemany("insert into AccountItems values (?,?,?,?,?)",
                    [(2, 7, t, 106328.2 if t == 1 else 0.0, 1) for t in range(31)])
    con.commit()
    con.close()
    tdir = tmp_path / "templates" / "Commission"
    tdir.mkdir(parents=True)
    (tdir / "Broker Commission.xml").write_text("<x/>", encoding="utf-8")
    (tdir / "NinjaTrader Brokerage Lifetime.xml").write_text("<x/>", encoding="utf-8")
    return tmp_path


def _con(root):
    return sqlite3.connect(sa.db_path(root))


def _count(root, where="1=1"):
    return _con(root).execute(f"select count(*) from Accounts where {where}").fetchone()[0]


def _backups(root):
    return list((root / "db").glob("*.bak-simaccount-*"))


def test_list_returns_only_sim_accounts_with_cash(root):
    rows = sa.list_sim_accounts(root)
    assert [r["name"] for r in rows] == ["Backtest", "Sim101", "SimOld"]
    assert [r["builtIn"] for r in rows] == [True, False, False]
    assert rows[1]["cashValue"] == pytest.approx(106328.2)
    assert rows[2]["initialCash"] == 50000.0 and rows[2]["cashValue"] is None


def test_list_works_with_uri_special_chars_in_path(tmp_path, root):
    import shutil
    odd = tmp_path.parent / f"{tmp_path.name} nt #8 %"  # '#' and '%' are legal in Windows names
    shutil.copytree(root, odd)
    try:
        assert len(sa.list_sim_accounts(odd)) == 3
    finally:
        shutil.rmtree(odd)


def test_add_mirrors_nt8_sim_row_and_seeds_balance(root):
    res = sa.add_sim_account(root, "SimNew", 25000, commission="Broker Commission")
    assert res["id"] == 10 and Path(res["backup"]).exists()  # max(Id) + 1
    con = _con(root)
    row = con.execute("select Provider, Denomination, ForexLotSize, SimulatorInitialCash, Commission, "
                      "DisplayName, AccountStatus, LiquidationState from Accounts where Name='SimNew'").fetchone()
    assert row == (15, 7, 1000, 25000.0, "Broker Commission", "SimNew", 1, 4)
    items = dict(con.execute("select ItemType, Value from AccountItems where Account=10").fetchall())
    assert len(items) == 31  # same item set as the newest existing sim account
    assert items[1] == 25000.0 and items[15] == 25000.0  # CashValue, NetLiquidation
    assert all(v == 0.0 for t, v in items.items() if t not in (1, 15))


def test_backup_is_the_pre_write_db(root):
    res = sa.add_sim_account(root, "SimNew", 25000)
    bak = sqlite3.connect(res["backup"])
    assert bak.execute("select count(*) from Accounts where Name='SimNew'").fetchone()[0] == 0
    assert bak.execute("select count(*) from Accounts").fetchone()[0] == 4


def test_add_defaults_commission_to_sim101s(root):
    sa.add_sim_account(root, "SimDefault", 100000)
    (comm,) = _con(root).execute("select Commission from Accounts where Name='SimDefault'").fetchone()
    assert comm == "NinjaTrader Brokerage Lifetime"


def test_add_commission_none_stores_null(root):
    sa.add_sim_account(root, "SimFree", 100000, commission="none")
    (comm,) = _con(root).execute("select Commission from Accounts where Name='SimFree'").fetchone()
    assert comm is None


@pytest.mark.parametrize("name,cash,commission,msg", [
    ("sim101", 1000, None, "already exists"),       # case-insensitive clash
    ("Bad Name", 1000, None, "invalid account name"),
    ("SimX", 0, None, "finite number > 0"),
    ("SimX", float("nan"), None, "finite number > 0"),
    ("SimX", float("inf"), None, "finite number > 0"),
    ("SimX", 1000, "Nope", "no commission template"),
    ("SimX", 1000, "broker commission", "Did you mean 'Broker Commission'"),  # case must match exactly
    ("SimX", 1000, r"..\Commission\Broker Commission", "no commission template"),
])
def test_add_rejects(root, name, cash, commission, msg):
    with pytest.raises(sa.SimAccountError, match=msg):
        sa.add_sim_account(root, name, cash, commission=commission)
    assert _count(root) == 4 and not _backups(root)


def test_dry_run_writes_nothing(root):
    res = sa.add_sim_account(root, "SimDry", 1000, dry_run=True)
    assert res["dryRun"] is True and res["id"] == 10 and res["backup"] is None
    assert _count(root, "Name='SimDry'") == 0 and not _backups(root)


def test_ensure_closed_runs_under_the_lock_and_aborts_everything(root):
    seen = {}

    def nt8_appeared():
        # Called while BEGIN IMMEDIATE is held: another writer must be locked out right now.
        other = sqlite3.connect(sa.db_path(root), timeout=0)
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            other.execute("begin immediate")
        other.close()
        seen["called"] = True
        raise sa.NT8RunningError("NinjaTrader is running")

    with pytest.raises(sa.NT8RunningError):
        sa.add_sim_account(root, "SimRace", 1000, ensure_closed=nt8_appeared)
    assert seen["called"]
    assert _count(root, "Name='SimRace'") == 0 and not _backups(root)


@pytest.mark.parametrize("listed", [True, None])
def test_library_default_guard_refuses_when_nt8_may_run(monkeypatch, root, listed):
    monkeypatch.setattr(sa.restart, "process_listed", lambda: (listed, "stub"))
    with pytest.raises(sa.NT8RunningError):
        sa.add_sim_account(root, "SimNoGuard", 1000)  # caller passed no ensure_closed
    assert _count(root, "Name='SimNoGuard'") == 0 and not _backups(root)


def test_wal_mode_refuses(root):
    con = _con(root)
    con.execute("pragma journal_mode=wal")
    con.close()
    with pytest.raises(sa.SimAccountError, match="WAL mode"):
        sa.add_sim_account(root, "SimX", 1000)
    assert not _backups(root)


def test_relative_root_works(monkeypatch, root):
    monkeypatch.chdir(root.parent)
    assert len(sa.list_sim_accounts(Path(root.name))) == 3


def test_schema_mismatch_refuses(root):
    con = _con(root)
    con.execute("alter table Accounts add column NewThing int")
    con.commit()
    con.close()
    with pytest.raises(sa.SimAccountError, match="differs from the 8.1.9.1 layout"):
        sa.add_sim_account(root, "SimX", 1000)


def test_backup_names_never_collide(root):
    a = sa.add_sim_account(root, "SimA", 1000)["backup"]
    b = sa.add_sim_account(root, "SimB", 1000)["backup"]
    assert a != b  # microsecond stamp; the first (pre-batch) backup survives the second write
    with pytest.raises(sa.SimAccountError, match="already exists"):
        sa.add_sim_account(root, "SimC", 1000, stamp=Path(a).name.split("bak-simaccount-")[1])


def test_set_changes_initial_cash_and_commission_only(root):
    res = sa.set_sim_account(root, "SimOld", cash=75000, commission="Broker Commission")
    assert res["changed"] == {"SimulatorInitialCash": [50000.0, 75000.0],
                              "Commission": ["NinjaTrader Brokerage Lifetime", "Broker Commission"]}
    assert Path(res["backup"]).exists()
    row = _con(root).execute("select SimulatorInitialCash, Commission from Accounts where Name='SimOld'").fetchone()
    assert row == (75000.0, "Broker Commission")


def test_set_no_change_takes_no_backup(root):
    res = sa.set_sim_account(root, "SimOld", cash=50000)
    assert res["changed"] == {} and res["backup"] is None and not _backups(root)


def test_set_dry_run(root):
    res = sa.set_sim_account(root, "SimOld", cash=1, dry_run=True)
    assert res["changed"] == {"SimulatorInitialCash": [50000.0, 1.0]} and res["backup"] is None
    assert _con(root).execute("select SimulatorInitialCash from Accounts where Name='SimOld'").fetchone() == (50000.0,)


@pytest.mark.parametrize("name,kwargs,msg", [
    ("PROP123", {"cash": 1}, "not a simulation account"),
    ("Backtest", {"cash": 1}, "built-in Strategy Analyzer account"),
    ("Ghost", {"cash": 1}, "no account named"),
    ("SimOld", {}, "nothing to change"),
    ("SimOld", {"cash": float("nan")}, "finite number > 0"),
    ("SimOld", {"display_name": " "}, "must not be empty"),
])
def test_set_rejects(root, name, kwargs, msg):
    with pytest.raises(sa.SimAccountError, match=msg):
        sa.set_sim_account(root, name, **kwargs)


def test_dotnet_ticks_epoch():
    assert sa.dotnet_ticks(0) == 621355968000000000


# ---- CLI ---------------------------------------------------------------------------------------

def _run(monkeypatch, capsys, root, argv, listed=False):
    monkeypatch.setenv("NT8_DIR", str(root))
    monkeypatch.setattr(cli.ntrestart, "process_listed", lambda: (listed, "stub"))
    rc = cli.main(argv)
    return rc, json.loads(capsys.readouterr().out)


@pytest.mark.parametrize("listed", [True, None])  # running, or process list unreadable
def test_cli_add_refuses_unless_nt8_known_closed(monkeypatch, capsys, root, listed):
    rc, out = _run(monkeypatch, capsys, root, ["simaccount", "add", "--name", "SimCli", "--cash", "5000"], listed)
    assert rc == 3 and out["status"] == "refused" and "--dry-run" in out["message"]
    assert not _backups(root) and _count(root, "Name='SimCli'") == 0


def test_cli_refuses_when_nt8_appears_mid_write(monkeypatch, capsys, root):
    answers = iter([(False, "stub"), (True, "NinjaTrader.exe 4242")])  # closed, then relaunched
    monkeypatch.setenv("NT8_DIR", str(root))
    monkeypatch.setattr(cli.ntrestart, "process_listed", lambda: next(answers))
    rc = cli.main(["simaccount", "add", "--name", "SimCli", "--cash", "5000"])
    out = json.loads(capsys.readouterr().out)
    assert rc == 3 and out["status"] == "refused"
    assert not _backups(root) and _count(root, "Name='SimCli'") == 0


def test_cli_warns_when_nt8_appears_after_commit(monkeypatch, capsys, root):
    answers = iter([(False, "stub"), (False, "stub"), (True, "NinjaTrader.exe 4242")])
    monkeypatch.setenv("NT8_DIR", str(root))
    monkeypatch.setattr(cli.ntrestart, "process_listed", lambda: next(answers))
    rc = cli.main(["simaccount", "add", "--name", "SimCli", "--cash", "5000"])
    out = json.loads(capsys.readouterr().out)
    assert rc == 0 and "WARNING: NinjaTrader is running now" in out["note"]


def test_cli_add_backs_up_then_writes(monkeypatch, capsys, root):
    rc, out = _run(monkeypatch, capsys, root, ["simaccount", "add", "--name", "SimCli", "--cash", "5000",
                                               "--commission", "Broker Commission"])
    assert rc == 0 and out["ok"] and out["id"] == 10 and out["next"]
    assert Path(out["backup"]).exists()
    assert _con(root).execute("select SimulatorInitialCash from Accounts where Name='SimCli'").fetchone() == (5000.0,)


def test_cli_add_bad_input_leaves_no_backup(monkeypatch, capsys, root):
    rc, out = _run(monkeypatch, capsys, root, ["simaccount", "add", "--name", "Sim101", "--cash", "5000"])
    assert rc == 1 and "already exists" in out["message"] and not _backups(root)


def test_cli_db_error_is_json(monkeypatch, capsys, root):
    sa.db_path(root).write_bytes(b"not a database")
    rc, out = _run(monkeypatch, capsys, root, ["simaccount", "list"])
    assert rc == 1 and out["status"] == "error" and "DatabaseError" in out["message"]


def test_cli_dry_run_allowed_while_running(monkeypatch, capsys, root):
    rc, out = _run(monkeypatch, capsys, root, ["simaccount", "add", "--name", "SimCli", "--cash", "5000",
                                               "--dry-run"], listed=True)
    assert rc == 0 and out["dryRun"] is True and out["backup"] is None and out["next"] is None


def test_cli_list_allowed_while_running(monkeypatch, capsys, root):
    rc, out = _run(monkeypatch, capsys, root, ["simaccount", "list"], listed=True)
    assert rc == 0 and [a["name"] for a in out["accounts"]] == ["Backtest", "Sim101", "SimOld"]


def test_cli_set_notes_reset(monkeypatch, capsys, root):
    rc, out = _run(monkeypatch, capsys, root, ["simaccount", "set", "--name", "SimOld", "--cash", "60000"])
    assert rc == 0 and "next Reset" in out["note"]
