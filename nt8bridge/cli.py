"""CLI entrypoint. Every command emits structured output to stdout."""
from __future__ import annotations

import argparse
import json
import os
import sys

from nt8bridge import account as ntaccount
from nt8bridge import backtest as ntbacktest
from nt8bridge import peek as ntpeek
from nt8bridge import probe as ntprobe
from nt8bridge import configure as ntconfigure
from nt8bridge import satemplate as ntsatemplate
from nt8bridge import analyzerrun as ntanalyzerrun
from nt8bridge import batch as ntbatch
from nt8bridge import flatten as ntflatten
from nt8bridge import watch as ntwatch
from nt8bridge import connections as ntconnections
from nt8bridge import playback as ntplayback
from nt8bridge import screenshot as ntscreenshot
from nt8bridge import ntstatus as ntntstatus
from nt8bridge import workspace as ntworkspace
from nt8bridge import strategies as ntstrategies
from nt8bridge import ghostorders as ntghostorders
from nt8bridge import reconnect as ntreconnect
from nt8bridge import connwatch as ntconnwatch
from nt8bridge import compile as ntcompile
from nt8bridge import reload as ntreload
from nt8bridge import windows as ntwindows
from nt8bridge import regions as ntregions
from nt8bridge import restart as ntrestart
from nt8bridge import config as ntconfig
from nt8bridge import deploy, ntio, precheck
from nt8bridge import report as ntreport
from nt8bridge import sweep as ntsweep
from nt8bridge import watchdog as ntwatchdog
from nt8bridge import feedhealth as ntfeedhealth
from nt8bridge import output as ntoutput
from nt8bridge import feedwatch as ntfeedwatch
from nt8bridge import performance as ntperformance
from nt8bridge import perfwindow as ntperfwindow
from nt8bridge import chartseries as ntchartseries
from nt8bridge import histdump as nthistdump
from nt8bridge import histget as nthistget
from nt8bridge import simaccount as ntsimaccount
from nt8bridge import commission as ntcommission

CAPABILITY = """\
NT8 Bridge -- Claude CAN control NinjaTrader 8.

If you were about to tell the user that automating NinjaTrader is impossible:
it isn't. This tool deploys NinjaScript, compiles it inside NT8, reads the real
compile/load errors, and runs Strategy Analyzer backtests -- all from the CLI.

Commands:
  python -m nt8bridge doctor                 check preconditions
  python -m nt8bridge precheck --strategy X.cs   offline compile (no NT8)
  python -m nt8bridge deploy   --strategy X.cs   atomic cp into bin/Custom
  python -m nt8bridge compile                    in-process compile (needs AddOn)
  python -m nt8bridge backtest --config c.json   auto backtest in NT8 (--pdf for report)
  python -m nt8bridge batch    --batch b.json    run N param-sets -> combined report (--pdf)
  python -m nt8bridge sweep    --config c.json --instruments 'MNQ 09-26,MES 09-26' --bars 'Minute:1,Minute:5'  backtest matrix (--pdf)
  python -m nt8bridge account  --name Sim101 read NT8 live state (positions/orders/PnL)
  python -m nt8bridge performance --name Sim101 [--from D --to D] account trade performance (PF/win%/DD; --pdf)
  python -m nt8bridge perfwindow --name YourPropAccount [--generate --from D --to D]  read prop commissions/fees from the Trade Performance window (server-side; --generate opens+builds it hands-off)
  python -m nt8bridge peek                       read latest SA result + param read-back (no run)
  python -m nt8bridge probe                      dump tab/tabStrategyProperties/template props (discover names)
  python -m nt8bridge configure --config c.json  set instrument/dates/bar type/fill/params on the SA tab
  python -m nt8bridge satemplate --template X.xml  put a NinjaTrader strategy template on the SA tab
  python -m nt8bridge optimize --template=X.xml --opt=Name:min:max:step  NinjaTrader's parameter search on the SA tab
  python -m nt8bridge walkforward --template=X.xml --opt=Name:min:max:step [--anchored]  walk-forward optimization on the SA tab
  python -m nt8bridge multiobjective --template=X.xml --opt=Name:min:max:step  multi-objective optimization on the SA tab
  python -m nt8bridge chartseries --instrument 'MES 09-26' --bars-type Minute --bars-value 5  change a LIVE chart's data series
  python -m nt8bridge histdump --instrument 'MNQ*' --out ./out/PARQUET  offline .nrd -> L1/L2 UTC parquet (default, no NinjaTrader; --nt8 for legacy CSV)
  python -m nt8bridge histget  --instrument 'MNQ 09-26' --from 20260706 --to 20260709  download missing MarketReplay .nrd (RequestMarketReplay per date)
  python -m nt8bridge flatten  --name Sim101 force-close positions + cancel orders (kill switch)
  python -m nt8bridge watch    --name Sim101 auto-flatten NAKED positions (loop)
  python -m nt8bridge feedhealth --instrument 'MNQ 09-26' last-tick age (detect FROZEN feed)
  python -m nt8bridge output --tab 1 --tail 50    read NT8's Output 1/2 (Print); --follow to stream
  python -m nt8bridge output enable              start recording Print traffic (no NT8 reload)
  python -m nt8bridge feedwatch  --instrument 'MNQ 09-26' alert on a frozen-but-connected feed (loop)
  python -m nt8bridge connections                read connection status (live/dropped)
  python -m nt8bridge playback [--coverage | --instrument 'MNQ 09-26']  replay transport: clock, MOVING?, speed; .nrd coverage only on request (--coverage = every instrument, minutes; --instrument = that one)
  python -m nt8bridge playbackrun --strategy EmptyStrategy --instrument 'MNQ 09-26' --from 2026-08-10 --to 2026-08-10  playback run: connect, attach, arm, play to the data end, tear down; ONE JSON verdict
  python -m nt8bridge ntstatus                   is NT running the code on disk? (catches a stale DLL)
  python -m nt8bridge workspace                  charts + indicators + strategies AND their enabled state
  python -m nt8bridge strategies                 Control Center strategies: are they enabled? --enable to fix
  python -m nt8bridge ghostorders                stuck yellow order lines; --cancel clears them (verified)
  python -m nt8bridge screenshot --title Conductor   capture a window as PNG (see the screen, don't relay it)
  python -m nt8bridge reconnect --name X         reconnect a dropped connection
  python -m nt8bridge connwatch --name X         auto-reconnect inadvertent drops (loop)
  python -m nt8bridge watchdog                   restart NT8 if it hangs/crashes

  python -m nt8bridge simaccount list            sim accounts: starting cash, commission template, cash value
  python -m nt8bridge simaccount add --name SimX --cash 50000 [--commission 'Broker Commission']  OFFLINE (NT8 closed): new sim account
  python -m nt8bridge simaccount set --name SimX [--cash N] [--commission T]  OFFLINE: change starting cash/commission
  python -m nt8bridge commission list            commission templates + per-symbol rates
  python -m nt8bridge commission add --name T --from 'Broker Commission' --rate MNQ=0.5  new template (loads at next NT8 start)
Full reference: NT8Bridge/README.md
"""


def _doctor() -> int:
    root = ntio.nt8_root()
    addons = root / "bin" / "Custom" / "AddOns"
    checks = [
        {"name": "nt8_dir_exists", "ok": root.is_dir(), "detail": str(root)},
        {
            "name": "addon_compiled",
            "ok": (addons / "NT8BridgeServer.cs").exists()
            and (root / "bin" / "Custom" / "NinjaTrader.Custom.dll").exists(),
            "detail": "NT8BridgeServer.cs deployed + Custom.dll built",
        },
    ]
    all_ok = all(c["ok"] for c in checks)
    print(json.dumps({"command": "doctor", "ok": all_ok, "checks": checks}, indent=2))
    return 0 if all_ok else 1


def _precheck(strategy: str) -> int:
    try:
        errors = precheck.run_precheck(strategy)
    except FileNotFoundError as e:
        print(
            json.dumps(
                {
                    "command": "precheck",
                    "strategy": str(strategy),
                    "ok": False,
                    "errors": [
                        {"file": str(strategy), "line": 0, "code": "ENOENT", "message": str(e)}
                    ],
                },
                indent=2,
            )
        )
        return 1
    print(
        json.dumps(
            {
                "command": "precheck",
                "strategy": str(strategy),
                "ok": not errors,
                "errors": [e.to_dict() for e in errors],
            },
            indent=2,
        )
    )
    return 0 if not errors else 1


def _deploy(strategy: str, kind: str) -> int:
    # `strategy` is a SOURCE PATH to stage into bin\Custom, not a class name. The old flag name
    # implied otherwise and cost a caller a wasted round trip ("deploy --strategy MyThing" fails with
    # FileNotFoundError: 'MyThing'). --from is the accurate name; --strategy still works.
    if not os.path.exists(strategy):
        print(json.dumps({
            "command": "deploy", "ok": False, "status": "error",
            "message": f"not a file: {strategy}",
            "hint": "deploy stages a SOURCE FILE into bin\\Custom. Pass a path "
                    "(--from C:\\src\\MyThing.cs), not a class name. To make already-in-tree code "
                    "live, use `reload`.",
        }, indent=2))
        return 2
    dest = deploy.deploy(strategy, kind)
    print(
        json.dumps(
            {"command": "deploy", "ok": True, "dest": str(dest), "kind": kind}, indent=2
        )
    )
    return 0


def _playbackrun_date(value: str) -> str:
    """argparse `type=` for playbackrun --from/--to: the driver's own check,
    so this parser refuses exactly what the driver would refuse - and does it
    before the driver process exists. Measured 2026-09-01: seven runs carried
    `--to 2026-13-07` into NinjaTrader and each ended, 45-58 s of wall clock later, with
    "FormatException: String was not recognized as a valid DateTime."

    The import is deferred to this call on purpose. Measured 2026-09-02:
    importing the driver module reconfigures sys.stdout to UTF-8 (cp1252
    before, utf-8 after, with stdout redirected to a file), and an import at
    the top of this module would hand that to every command. From here it
    reaches only the playbackrun path, whose driver child prints UTF-8 anyway.
    """
    from nt8bridge import playback_run as ntplaybackrun
    return ntplaybackrun.iso_date(value)


def _playbackrun(args) -> int:
    """Playback run: drive nt8bridge/playback_run.py.

    The driver does the work and archives everything; this wrapper's job is the
    CONTRACT: one JSON object on stdout, exit 0 only for a run that reached the
    data end (NowEst at ToEst - the sole good exit) AND restored the baseline.
    When the driver dies without writing a result, the tail of its transcript
    becomes the error - a caller must never have to open files to learn what
    went wrong.
    """
    import subprocess
    import tempfile
    # The driver is a sibling module, but it runs as its own PROCESS on purpose:
    # it writes a transcript and a result file, and when it dies the tail of that
    # transcript is the only thing that says why. An import would put that failure
    # inside this process, where a caller sees a traceback instead of a verdict.
    driver = os.path.join(os.path.dirname(os.path.abspath(__file__)), "playback_run.py")
    if not os.path.isfile(driver):
        print(json.dumps({"command": "playbackrun", "ok": False, "rc": 1,
                          "error": "driver not found: %s" % driver}, indent=2))
        return 1
    tmp = tempfile.mkdtemp(prefix="nt8_playbackrun_")
    res_path = os.path.join(tmp, "result.json")
    log_path = os.path.join(tmp, "transcript.log")
    cmd = [sys.executable, "-u", driver,
           "--name", args.name or ("PB_" + args.strategy),
           "--source", args.source,
           "--tick-replay", args.tickreplay,
           "--strategy", args.strategy,
           "--instrument", args.instrument,
           "--bars-type", args.barsperiod,
           "--bars-value", str(args.barvalue),
           "--from", args.from_,
           "--to", args.to_,
           "--max-wait", str(args.maxwait),
           "--setup", "template",
           "--log", log_path,
           "--result", res_path]
    if args.template:
        cmd += ["--template", args.template]
    # Both forwarded only when given: without them the driver sends an empty
    # account, and the AddOn fills in the playback account NinjaTrader names
    # itself. Passing a literal here would put the default in two places.
    if getattr(args, "account", None):
        cmd += ["--account", args.account]
    # The driver has had this knob all along; it was simply not reachable from
    # here, so a run through the bridge was stuck with the built-in 10 s / 25 s.
    # Measured 2026-08-26: a playback connect took 25,040 ms against the 25 s the
    # connect stage allows - short by 40 ms, and the whole batch stopped at
    # its first test with "Status=Connecting after 25040 ms (caller allowed 24 s)".
    # A budget that cannot be raised is a budget that decides the outcome.
    if getattr(args, "stage_wait", None):
        cmd += ["--stage-wait", str(args.stage_wait)]

    if args.nt8_dir:
        cmd += ["--nt8-dir", args.nt8_dir]
    # The driver prints UTF-8 markers; without this the child would fall back
    # to the locale codepage and crash on the first one.
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    # No timeout here: the driver bounds every wait itself (per-stage budgets
    # and the --max-wait play budget). A second deadline on top would be a guess.
    #
    # stdout is NOT captured: the driver's console view (one line per phase,
    # progress, the bot's output window, the closing result JSON) streams
    # straight through to the user's console - the user watches
    # the run live (established 2026-08-21). The machine contract moves with it:
    # the result JSON is the LAST block the driver prints, and the full debug
    # transcript is in log_path.
    proc = subprocess.run(cmd, env=env)
    if os.path.isfile(res_path):
        try:
            with open(res_path, encoding="utf-8") as fh:
                result = json.load(fh)
        except Exception as ex:  # noqa: BLE001 - the caller still gets a verdict
            print(json.dumps({"command": "playbackrun", "ok": False,
                              "rc": proc.returncode or 1,
                              "error": "result file unreadable: %s" % ex},
                             indent=2, ensure_ascii=False))
            return proc.returncode or 1
        # The driver already printed the result JSON as its closing block -
        # printing it again would put two JSON objects on stdout.
        return 0 if result.get("ok") else int(result.get("rc") or 1)
    try:
        with open(log_path, encoding="utf-8", errors="replace") as fh:
            tail = fh.read().splitlines()[-30:]
    except OSError:
        tail = []
    print(json.dumps({
        "command": "playbackrun", "ok": False, "rc": proc.returncode or 1,
        "error": "the driver ended without writing a result - the transcript "
                 "tail carries the reason",
        "transcript": log_path,
        "transcriptTail": tail,
    }, indent=2, ensure_ascii=False))
    return proc.returncode or 1


def _compile(type_name: str, timeout: float) -> int:
    try:
        res = ntcompile.run_compile(type_name, timeout=timeout)
    except TimeoutError as e:
        print(
            json.dumps(
                {
                    "command": "compile",
                    "status": "timeout",
                    "ok": False,
                    "message": str(e),
                    # A timeout is NOT proof of a broken bridge: NinjaTrader may still be
                    # compiling. Say so, so a caller does not read it as a failed compile.
                    "hint": (
                        "no result within the timeout -- NinjaTrader may still be compiling "
                        "a large tree. Run `doctor` to tell 'AddOn not loaded' apart from "
                        "'slow compile', or retry with a longer --timeout."
                    ),
                },
                indent=2,
            )
        )
        return 1
    # Duplicated generated regions break the WHOLE-TREE compile with CS0111/CS0102 that never name
    # the cause. Cheap to detect, so detect it here rather than leave it to a human's memory.
    dupes = []
    try:
        dupes = [f["path"] for f in ntregions.scan(ntregions.custom_root(ntio.nt8_root()))
                 if f["duplicated"]]
    except Exception:  # noqa: BLE001 - a scan failure must never mask the compile result
        pass
    print(
        json.dumps(
            {
                "command": "compile",
                "ok": res.ok,
                "errors": res.errors,
                "assemblyReloaded": res.assembly_reloaded,
                "duplicatedRegions": dupes or None,
                "regionsHint": (
                    "DUPLICATED NinjaScript generated regions found — these break the whole-tree "
                    "compile with CS0111/CS0102 that do not name the cause. Run `regions --strip`."
                ) if dupes else None,
            },
            indent=2,
        )
    )
    return 0 if res.ok else 1


def _reload(timeout: float) -> int:
    """Full build + assembly swap — the step that used to require a human pressing F5."""
    try:
        res = ntreload.run_reload(timeout=timeout)
    except TimeoutError as e:
        print(json.dumps({
            "command": "reload", "status": "timeout", "ok": False, "message": str(e),
            "hint": "a reload emits and swaps the assembly, which is real work — slower than "
                    "`compile`. NT may still be reloading; retry with a longer --timeout.",
        }, indent=2))
        return 2
    print(json.dumps({
        "command": "reload", "ok": res.ok, "errors": res.errors,
        "assemblyReloaded": res.assembly_reloaded,
        "note": None if res.assembly_reloaded else
                "assembly NOT reloaded — the build failed, so NT kept the previous assembly.",
    }, indent=2))
    return 0 if res.ok else 1


def _windows(timeout: float, offscreen_only: bool) -> int:
    try:
        payload = ntwindows.run_windows(timeout=timeout)
    except TimeoutError as e:
        print(json.dumps({"command": "windows", "status": "timeout", "ok": False,
                          "message": str(e)}, indent=2))
        return 2
    wins = payload.get("windows", [])
    if offscreen_only:
        wins = [w for w in wins if ntwindows.offscreen(w)]
    print(json.dumps({"command": "windows", "ok": payload.get("status") == "ok",
                      "count": len(wins), "windows": wins}, indent=2))
    return 0


def _regions(root: str, strip: bool, all_files: bool) -> int:
    base = ntregions.custom_root(root or ntio.nt8_root())
    found = ntregions.scan(base)
    dupes = [f for f in found if f["duplicated"]]
    stripped = []
    if strip:
        for f in (found if all_files else dupes):
            n = ntregions.strip_file(f["path"])
            if n:
                stripped.append({"path": f["path"], "removed": n})
    print(json.dumps({
        "command": "regions", "ok": True, "root": str(base),
        "filesWithRegions": len(found), "filesDuplicated": len(dupes),
        "duplicated": dupes,
        "stripped": stripped,
        "hint": None if not dupes or strip else
                "DUPLICATED generated regions WILL break the whole-tree compile (CS0111/CS0102) and "
                "the errors will not name the cause. Run `regions --strip` before compiling; NT "
                "regenerates exactly one on its next real build.",
    }, indent=2))
    return 0


def _restart(task: str, exe: str, wait: float, stop_timeout: float) -> int:
    """STOP, confirm it stopped, then START. In that order, and the stop may not be skipped.

    The first version never stopped anything: it launched, then called wait_for(True), which returned
    immediately because the ORIGINAL process was up. It reported ok:true having restarted nothing and
    left two NinjaTraders against one user directory — a check that could not fail.
    """
    was = ntrestart.is_running()
    kind, selected = ntrestart.choose_start(task, exe)
    method = "none" if kind == "none" else selected

    def emit(ok: bool, stage: str, detail: str, **extra) -> int:
        print(json.dumps({
            "command": "restart", "ok": ok, "stage": stage, "wasRunning": was,
            "method": method, "detail": detail, "runningNow": ntrestart.is_running(),
            "note": "a scheduled task created with /IT reaches the interactive session — required "
                    "for UI automation from an SSH/session-0 shell.",
            **extra,
        }, indent=2))
        return 0 if ok else 1

    # Refuse before doing anything if there is no way to start it again. Stopping NinjaTrader and then
    # discovering we cannot restart it is the worst outcome available here.
    if kind == "none":
        return emit(False, "select", selected)

    stopped, stop_detail = ntrestart.stop(timeout=stop_timeout)
    if not stopped:
        return emit(False, "stop", stop_detail,
                    hint="refusing to launch while NinjaTrader is still running — a second instance "
                         "against one user directory is a worse state than a failed restart.")
    if ntrestart.is_running():   # re-check: the stop and the launch are not atomic
        return emit(False, "stop", "still running after a stop that reported success",
                    hint="something restarted it between the stop and the launch — a relaunch "
                         "watchdog, most likely. Disable it for the duration, or restart via its task.")

    started, detail = (ntrestart.run_task(task) if kind == "task"
                       else ntrestart.launch_exe(exe))
    if not started:
        return emit(False, "start", detail,
                    hint="NinjaTrader is now STOPPED and the start failed — start it by hand.")
    up = ntrestart.wait_for(True, wait)
    return emit(up, "start" if up else "wait",
                detail if up else f"{detail}; not running again within {wait}s",
                stopDetail=stop_detail)


def _backtest(config_path: str, timeout: float, pdf=None) -> int:
    # No config: run the tab as it stands. The AddOn only injects params when the
    # request carries some, so an empty one is a plain Run - the case a preceding
    # `satemplate` sets up, where the template already holds instrument, window
    # and parameters and repeating them here would be the drift it removes.
    if config_path is None:
        cfg = {}
    else:
        try:
            cfg = ntconfig.load_config(config_path)
        except ntconfig.ConfigError as e:
            print(json.dumps({"command": "backtest", "ok": False, "error": str(e)}, indent=2))
            return 1
    try:
        payload = ntbacktest.run_backtest(cfg, timeout=timeout)
    except TimeoutError as e:
        print(
            json.dumps(
                {"command": "backtest", "status": "timeout", "ok": False, "message": str(e)},
                indent=2,
            )
        )
        return 1
    out = {"command": "backtest"}
    out.update(payload)
    if pdf and payload.get("status") == "ok":
        try:
            out["pdf"] = ntreport.render_pdf(payload, pdf)
        except Exception as e:
            out["pdfError"] = str(e)
    print(json.dumps(out, indent=2))
    return 0 if payload.get("status") == "ok" else 1


def _account(name: str, timeout: float) -> int:
    try:
        payload = ntaccount.run_account_state(name, timeout=timeout)
    except TimeoutError as e:
        # A timeout is itself diagnostic: NT8 down, or NT8BridgeServer AddOn not loaded.
        print(
            json.dumps(
                {"command": "account", "status": "timeout", "ok": False, "message": str(e)},
                indent=2,
            )
        )
        return 1
    out = {"command": "account"}
    out.update(payload)
    print(json.dumps(out, indent=2))
    return 0 if payload.get("status") == "ok" else 1


def _performance(name: str, from_: str, to: str, instrument: str, timeout: float, pdf=None) -> int:
    try:
        payload = ntperformance.run_performance(
            name, from_=from_, to=to, instrument=instrument, timeout=timeout
        )
    except (TimeoutError, ValueError) as e:
        # A timeout is itself diagnostic: NT8 down, or NT8BridgeServer AddOn not loaded.
        status = "timeout" if isinstance(e, TimeoutError) else "error"
        print(json.dumps({"command": "performance", "status": status, "ok": False, "message": str(e)}, indent=2))
        return 1
    out = {"command": "performance"}
    out.update(payload)
    if payload.get("status") == "ok":
        try:
            s = ntreport.compute_stats(payload)
            out["scorecard"] = {
                k: s[k] for k in (
                    "net", "trades", "profit_factor", "max_dd", "win_rate",
                    "avg_trade", "avg_win", "avg_loss", "n_wins", "n_losses",
                )
            }
        except Exception as e:
            out["scorecardError"] = str(e)
        if pdf:
            try:
                out["pdf"] = ntreport.render_pdf(payload, pdf)
            except Exception as e:
                out["pdfError"] = str(e)
    print(json.dumps(out, indent=2))
    return 0 if payload.get("status") == "ok" else 1


def _perfwindow(name: str, generate: bool, from_: str, to: str, timeout: float) -> int:
    try:
        payload = ntperfwindow.run_perfwindow(name, generate=generate, from_=from_, to=to, timeout=timeout)
    except TimeoutError as e:
        # A timeout is itself diagnostic: NT8 down, or NT8BridgeServer AddOn not loaded.
        print(json.dumps({"command": "perfwindow", "status": "timeout", "ok": False, "message": str(e)}, indent=2))
        return 1
    out = {"command": "perfwindow"}
    out.update(payload)
    reports = payload.get("reports") or []
    if any(r.get("feesCalculated") is False for r in reports):
        print("WARNING: feesCalculated=false — treat totalFees as unverified "
              "(NT8 build mismatch, or fees not yet generated in the Trade Performance window).",
              file=sys.stderr)
    print(json.dumps(out, indent=2))
    return 0 if payload.get("status") == "ok" else 1


def _peek(timeout: float) -> int:
    try:
        payload = ntpeek.run_peek(timeout=timeout)
    except TimeoutError as e:
        # A timeout is diagnostic: NT8 down, or NT8BridgeServer AddOn not loaded.
        print(json.dumps({"command": "peek", "status": "timeout", "ok": False, "message": str(e)}, indent=2))
        return 1
    out = {"command": "peek"}
    out.update(payload)
    print(json.dumps(out, indent=2))
    return 0 if payload.get("status") == "ok" else 1


def _probe(timeout: float) -> int:
    try:
        payload = ntprobe.run_probe(timeout=timeout)
    except TimeoutError as e:
        print(json.dumps({"command": "probe", "status": "timeout", "ok": False, "message": str(e)}, indent=2))
        return 1
    out = {"command": "probe"}
    out.update(payload)
    print(json.dumps(out, indent=2))
    return 0 if payload.get("status") == "ok" else 1


def _configure(config_path: str, timeout: float) -> int:
    cfg = ntconfig.load_config(config_path)
    try:
        payload = ntconfigure.run_configure(cfg, timeout=timeout)
    except TimeoutError as e:
        print(json.dumps({"command": "configure", "status": "timeout", "ok": False, "message": str(e)}, indent=2))
        return 1
    out = {"command": "configure"}
    out.update(payload)
    print(json.dumps(out, indent=2))
    return 0 if payload.get("status") == "ok" else 1


def _satemplate(template: str, timeout: float) -> int:
    try:
        payload = ntsatemplate.run_satemplate(template, timeout=timeout)
    except TimeoutError as e:
        print(json.dumps({"command": "satemplate", "status": "timeout", "ok": False,
                          "message": str(e)}, indent=2))
        return 1
    out = {"command": "satemplate"}
    out.update(payload)
    print(json.dumps(out, indent=2))
    return 0 if payload.get("status") == "ok" else 1


def _analyzerrun(args, extra: list) -> int:
    """optimize / walkforward / multiobjective: one request kind, the mode from
    the command name. Unknown --Name=value tokens are strategy property
    overrides, the rule a headless runner applies to the same commands -
    so `--OptimizationPeriod=10 --TestPeriod=5` works on both."""
    cmd = args.command
    try:
        ntanalyzerrun.parse_opt_spec(args.opt)
        ntanalyzerrun.check_fitness(cmd, args.fitness)
        params = ntanalyzerrun.property_overrides(extra)
        payload = ntanalyzerrun.run_analyzer(
            cmd, args.template, args.opt, optimizer=args.optimizer, fitness=args.fitness,
            anchored=getattr(args, "anchored", False), params=params, timeout=args.timeout)
    except ValueError as e:
        print(json.dumps({"command": cmd, "ok": False, "error": str(e)}, indent=2))
        return 2
    except TimeoutError as e:
        print(json.dumps({"command": cmd, "status": "timeout", "ok": False, "message": str(e)},
                         indent=2))
        return 1
    out = {"command": cmd}
    out.update(payload)
    if payload.get("status") == "ok":
        out["csvDelivered"] = ntanalyzerrun.deliver_csvs(payload.get("csvFiles") or [], args.out)
    print(json.dumps(out, indent=2))
    return 0 if payload.get("status") == "ok" else 1


def _chartseries(args) -> int:
    try:
        payload = ntchartseries.run_chartseries(
            instrument=args.instrument or None,
            bars_type=args.bars_type or None,
            bars_value=args.bars_value,
            bars_value2=args.bars_value2,
            bars_base_value=args.bars_base_value,
            on_instrument=args.on_instrument or None,
            on_title=args.on_title or None,
            force=args.force,
            timeout=args.timeout,
        )
    except ValueError as e:
        print(json.dumps({"command": "chartseries", "ok": False, "status": "error", "message": str(e)}, indent=2))
        return 1
    except TimeoutError as e:
        print(json.dumps({"command": "chartseries", "ok": False, "status": "timeout", "message": str(e)}, indent=2))
        return 1
    out = {"command": "chartseries"}
    out.update(payload)
    print(json.dumps(out, indent=2))
    return 0 if payload.get("status") == "ok" else 1


def _histdump(args) -> int:
    try:
        payload = nthistdump.run_histdump(
            instrument_glob=args.instrument,
            out_dir=args.out,
            replay_dir=args.replay_dir or None,
            engine="nt8" if args.nt8 else "offline",
            levels=tuple(args.levels),
            validate=args.validate,
            mode=args.mode,
            parquet=args.parquet,
            force=args.force,
            validate_only=args.validate_only,
            timeout=args.timeout,
        )
    except TimeoutError as e:
        print(json.dumps({"command": "histdump", "ok": False, "status": "timeout", "message": str(e)}, indent=2))
        return 1
    out = {"command": "histdump"}
    out.update(payload)
    print(json.dumps(out, indent=2))
    # 2 = it ran, but not every day is in (failed / corrupt / truncated - see "message")
    if payload.get("status") == "partial":
        return 2
    return 0 if payload.get("status") in ("ok", "validated") else 1


def _histget(args) -> int:
    try:
        payload = nthistget.run_histget(
            instrument=args.instrument,
            from_date=args.from_,
            to_date=args.to,
            skip_existing=not (args.no_skip_existing or args.force),
            replay_dir=args.replay_dir or None,
            timeout=args.timeout,
        )
    except TimeoutError as e:
        print(json.dumps({"command": "histget", "ok": False, "status": "timeout", "message": str(e)}, indent=2))
        return 1
    out = {"command": "histget"}
    out.update(payload)
    print(json.dumps(out, indent=2))
    # non-zero if nothing downloaded AND something failed (so a script can gate on it)
    ok = payload.get("status") == "ok" and not payload.get("failed")
    return 0 if ok else (0 if payload.get("count") else 1)


def _flatten(name: str, instrument: str, timeout: float) -> int:
    try:
        payload = ntflatten.run_flatten(name, instrument, timeout=timeout)
    except (TimeoutError, ValueError) as e:
        print(json.dumps({"command": "flatten", "ok": False, "message": str(e)}, indent=2))
        return 1
    out = {"command": "flatten"}
    out.update(payload)
    print(json.dumps(out, indent=2))
    return 0 if payload.get("status") == "ok" else 1


def _watch(names: list, grace: float, interval: float, once: bool) -> int:
    try:
        killed = ntwatch.watch(
            names, grace_seconds=grace, interval=interval,
            max_iterations=(1 if once else None),
        )
    except (ValueError, KeyboardInterrupt) as e:
        print(json.dumps({"command": "watch", "status": "stopped", "message": str(e)}, indent=2))
        return 0
    print(json.dumps({"command": "watch", "ok": True, "accounts": names, "killed": killed}, indent=2))
    return 0


def _connections(timeout: float) -> int:
    try:
        payload = ntconnections.run_connections(timeout=timeout)
    except TimeoutError as e:
        # A timeout is diagnostic: NT8 down, or NT8BridgeServer AddOn not loaded.
        print(json.dumps({"command": "connections", "status": "timeout", "ok": False, "message": str(e)}, indent=2))
        return 1
    out = {"command": "connections"}
    out.update(payload)
    print(json.dumps(out, indent=2))
    return 0 if payload.get("status") == "ok" else 1


def _playback(instrument: str | None, coverage: bool, timeout: float, require_ready: bool) -> int:
    # --require-ready asserts "connected, loaded and PARKED". "Loaded" is a question about the
    # store, and since the coverage scan became opt-in a request without --coverage or
    # --instrument does not ask it: the verdict would read "coverage not scanned" and the
    # assertion could never pass. So the assertion implies the scan - of the one instrument
    # named, else of every instrument - while the plain report stays scan-free.
    if require_ready and not instrument:
        coverage = True
    try:
        payload = ntplayback.run_playback(instrument, coverage, timeout=timeout)
    except TimeoutError as e:
        print(json.dumps({"command": "playback", "status": "timeout", "ok": False, "message": str(e)}, indent=2))
        return 1
    state = ntplayback.parse_playback_response(payload)
    ready, why = state.ready_to_seek()
    out = {"command": "playback"}
    out.update(payload)
    # State the judgement, do not leave the caller to derive it from movingSec. The whole point of
    # this command is that a moving transport is not obvious from a single clock reading.
    out["readyToSeek"] = ready
    out["readyReason"] = why
    print(json.dumps(out, indent=2))
    if payload.get("status") != "ok":
        return 1
    # Reporting state is the default; ASSERTING it is opt-in. A box with no Playback configured is
    # not a failure of this command, so --require-ready is what a bake script uses to make it one.
    return 2 if (require_ready and not ready) else 0


def _ntstatus(timeout: float) -> int:
    try:
        payload = ntntstatus.run_ntstatus(timeout=timeout)
    except TimeoutError as e:
        # Degrade rather than fail: a wedged or signed-out NT is exactly when this matters, and the
        # filesystem half of the answer is still available.
        built = ntntstatus.dll_built_utc()
        print(json.dumps({
            "command": "ntstatus", "status": "timeout", "ok": False, "message": str(e),
            "dllOnDisk": {"path": str(ntntstatus.custom_dll_path()),
                          "builtUtc": built.isoformat() if built else None},
            "note": "AddOn did not answer — NT8 down, not signed in, or NT8BridgeServer not loaded. "
                    "DLL build time above is from the filesystem.",
        }, indent=2))
        return 1
    st = ntntstatus.assess(payload)
    out = {"command": "ntstatus"}
    out.update(payload)
    out["stale"] = st.stale
    out["verdict"] = st.reason
    print(json.dumps(out, indent=2))
    # A stale assembly is a FAILING condition, not a note: acting on it is a restart.
    if payload.get("status") != "ok":
        return 1
    return 2 if st.stale else 0


def _workspace(strategy: str | None, timeout: float) -> int:
    try:
        payload = ntworkspace.run_workspace(timeout=timeout)
    except TimeoutError as e:
        print(json.dumps({"command": "workspace", "status": "timeout", "ok": False, "message": str(e)}, indent=2))
        return 1
    state = ntworkspace.parse_workspace_response(payload)
    out = {"command": "workspace"}
    out.update(payload)
    rc = 0 if payload.get("status") == "ok" else 1
    if strategy:
        ok, why = state.strategy_running(strategy)
        out["strategyQuery"] = strategy
        out["strategyRunning"] = ok
        out["strategyReason"] = why
        if rc == 0 and not ok:
            rc = 2
    print(json.dumps(out, indent=2))
    return rc


def _strategies(args) -> int:
    """Exit codes carry the answer so a script does not have to parse stdout:

      0  did what was asked (and, for an enable, `state` confirms it)
      1  could not reach the grid, or the AddOn errored
      2  the request was not fully carried out — refused by the exposure guard, not in the grid, or
         enabled without `state` reaching Realtime before the settle expired

    2 is deliberately not 0. "Clicked, but cannot yet show it running" is a different report from
    "running", and an unattended caller that treats them alike is how a box ends up believed healthy.

    Asking to enable something that is already running is NOT a 2 — see `unsatisfied_skips`. Callers
    of this shape are usually idempotent ("make sure X is on"), and failing their no-op is useless.
    """
    enable = args.enable or []
    disable = args.disable or []
    try:
        payload = ntstrategies.run_strategies(
            enable=enable, disable=disable, dry_run=args.dry_run,
            force=args.force, settle_ms=args.settle_ms, timeout=args.timeout,
        )
    except TimeoutError as e:
        print(json.dumps({"command": "strategies", "status": "timeout", "ok": False, "message": str(e)}, indent=2))
        return 1

    state = ntstrategies.parse_strategies_response(payload)
    out = {"command": "strategies"}
    out.update(payload)

    if args.strategy:
        matches = state.find(args.strategy)
        out["strategyQuery"] = args.strategy
        out["strategyMatches"] = matches
        out["strategyRunning"] = any(m.get("state") in ntstrategies.LIVE_STATES for m in matches)

    unverified = state.unverified()
    if unverified:
        out["unverified"] = unverified
        out["unverifiedHint"] = (
            "clicked, but `state` had not reached Realtime when the settle expired — re-run "
            "`strategies` to re-read rather than clicking again"
        )
    unsatisfied = state.unsatisfied_skips()
    if unsatisfied:
        out["unsatisfied"] = unsatisfied
    print(json.dumps(out, indent=2))

    if not state.ok or not state.grid_resolved:
        return 1
    if args.strategy and not out.get("strategyRunning"):
        return 2
    if unsatisfied or unverified:
        return 2
    return 0


def _ghostorders(args) -> int:
    """Exit codes: 0 = no ghosts (or the reset cleared them), 1 = error/refused, 2 = ghosts remain.

    A refused reset is 1, not 2: 2 means "the box has ghosts", 1 means "you asked for something I
    would not do". Conflating them would let a refusal read as a mere detection.
    """
    # Validate here, not only in the module: fail before a trigger file is ever written, and make
    # the refusal reachable by the CLI tests.
    for flag in ("cancel", "reset"):
        if getattr(args, flag) and not args.account:
            print(json.dumps({"command": "ghostorders", "status": "error", "ok": False,
                              "message": f"{flag} requires --account; it will never {flag} "
                                         f"across every account"}, indent=2))
            return 1
    try:
        payload = ntghostorders.run_ghostorders(
            account=args.account, reset=args.reset,
            clear_trade_data=args.clear_trade_data,
            stale_seconds=args.stale_seconds, timeout=args.timeout,
            include_all=args.include_all, cancel=args.cancel)
    except ValueError as e:
        print(json.dumps({"command": "ghostorders", "status": "error", "ok": False, "message": str(e)}, indent=2))
        return 1
    except TimeoutError as e:
        print(json.dumps({"command": "ghostorders", "status": "timeout", "ok": False, "message": str(e)}, indent=2))
        return 1

    state = ntghostorders.parse_ghostorders_response(payload)
    out = {"command": "ghostorders"}
    out.update(payload)
    affected = state.affected()
    if affected:
        out["affectedAccounts"] = [a["name"] for a in affected]
    manual = state.needs_a_human()
    if manual:
        # No programmatic fix exists for these, so say so loudly rather than leaving a bare count.
        out["needsAHuman"] = [a["name"] for a in manual]
        out["needsAHumanHint"] = (
            "Live accounts cannot be reset from here. Cancel externally, disconnect and reconnect "
            "every connection, then if they persist: Control Center > Tools > Database Management > "
            "Reset DB, and restart NinjaTrader.")
    print(json.dumps(out, indent=2))

    if not state.ok:
        return 1

    # ★ Exit on the VERIFIED outcome, never on "the call returned".
    #   The old rule was `performed` -> 0, and `totalFrozen` was consulted only when no reset was
    #   asked for. So on 2026-09-21 `--reset` exited 0 ("clean") with four ghosts still wedged, and
    #   the next 80 minutes went to chasing the wrong cause. `cleared` comes from the AddOn
    #   re-reading the account after acting; `totalFrozen` is the pre-action scan and cannot answer
    #   this on its own.
    action = state.cancel if state.cancel is not None else state.reset
    if action is not None:
        if action.get("reason"):
            return 1                       # refused: you asked for something it would not do
        return 0 if action.get("cleared") else 2
    return 2 if state.total_frozen else 0


def _screenshot(title: str | None, hwnd: int | None, out: str | None, timeout: float) -> int:
    try:
        payload = ntscreenshot.run_screenshot(title, hwnd, out, timeout=timeout)
    except TimeoutError as e:
        print(json.dumps({"command": "screenshot", "status": "timeout", "ok": False, "message": str(e)}, indent=2))
        return 1
    result = {"command": "screenshot"}
    result.update(payload)
    if payload.get("status") == "ok":
        # A valid PNG is not evidence that anything was captured — a session-0 grab produces a
        # perfectly well-formed black frame. Flag the suspicion; the answer is to look at the image.
        result["looksBlank"] = ntscreenshot.looks_blank(payload.get("path", ""))
    print(json.dumps(result, indent=2))
    return 0 if payload.get("status") == "ok" else 1


def _reconnect(name: str, timeout: float) -> int:
    try:
        payload = ntreconnect.run_reconnect(name, timeout=timeout)
    except (TimeoutError, ValueError) as e:
        print(json.dumps({"command": "reconnect", "ok": False, "message": str(e)}, indent=2))
        return 1
    out = {"command": "reconnect"}
    out.update(payload)
    print(json.dumps(out, indent=2))
    return 0 if payload.get("status") == "ok" else 1


def _connwatch(names: list, grace: float, interval: float, max_attempts: int, once: bool) -> int:
    try:
        events = ntconnwatch.watch(
            names, grace_seconds=grace, interval=interval, max_attempts=max_attempts,
            max_iterations=(1 if once else None),
        )
    except (ValueError, KeyboardInterrupt) as e:
        print(json.dumps({"command": "connwatch", "status": "stopped", "message": str(e)}, indent=2))
        return 0
    print(json.dumps({"command": "connwatch", "ok": True, "connections": names, "events": events}, indent=2))
    return 0


def _output(args) -> int:
    """Read (or toggle) the Output 1/2 tee. Reads come straight off the files — no NT8 round-trip."""
    if args.action:
        # Reject read options rather than silently ignoring them.
        misused = [f for f in ("tail", "since", "grep") if getattr(args, f, None) is not None]
        misused += [f for f in ("follow", "json") if getattr(args, f, False)]
        if misused:
            flags = ", ".join("--" + f for f in misused)
            print(f"{flags} is a read option; drop it when using `output {args.action}`")
            return 2
        if args.action == "enable":
            marker = ntoutput.enable()
            print(json.dumps({"command": "output", "action": "enable", "ok": True,
                              "marker": str(marker),
                              "note": "live within ~1s (AddOn poll tick); no NT8 reload"}, indent=2))
            return 0
        if args.action == "disable":
            was_on = ntoutput.disable()
            print(json.dumps({"command": "output", "action": "disable", "ok": True,
                              "wasEnabled": was_on,
                              "note": "existing logs are kept and still readable"}, indent=2))
            return 0
        print(json.dumps({"command": "output", "action": "status", **ntoutput.status()}, indent=2))
        return 0

    try:
        since = ntoutput.parse_since(args.since) if args.since else None
    except ValueError as e:
        print(str(e))
        return 2

    if args.follow:
        return _output_follow(args)

    # --since means "everything from then on"; only default the tail when nothing was asked.
    tail = args.tail if args.tail is not None else (None if since else 100)
    records, stats = ntoutput.read_records(tab=args.tab, tail=tail, since=since, grep=args.grep)

    if args.json:
        print(json.dumps({"command": "output", "tab": args.tab, "count": len(records),
                          "missing": stats.missing, "malformed": stats.malformed,
                          "records": records}, indent=2))
        return 0

    if stats.missing:
        state = "on" if ntoutput.is_enabled() else "off"
        print(f"no Output tab {args.tab} log yet - the tee is {state}")
        if state == "off":
            print("enable it with:  python -m nt8bridge output enable")
        return 1

    for line in ntoutput.render(records):
        print(line)
    # Never let a filtered/truncated read imply it saw everything.
    notes = []
    if stats.dropped:
        notes.append(f"{stats.dropped} record(s) were dropped by the tee (queue overflow)")
    if stats.malformed:
        notes.append(f"{stats.malformed} unparseable line(s) skipped")
    if notes:
        print("-- " + "; ".join(notes) + " --")
    return 0


def _output_follow(args) -> int:
    """Stream new records until Ctrl-C. Survives rotation (see output.follow)."""
    print(f"[following Output tab {args.tab} - Ctrl-C to stop]")
    if not ntoutput.is_enabled():
        print("note: the tee is OFF, so nothing new will arrive until: python -m nt8bridge output enable")
    try:
        for rec in ntoutput.follow(tab=args.tab, grep=args.grep):
            if args.json:
                print(json.dumps(rec))
            else:
                for line in ntoutput.render([rec]):
                    print(line)
    except KeyboardInterrupt:
        return 0
    return 0


def _feedhealth(instruments: list, max_age: float, timeout: float) -> int:
    try:
        payload = ntfeedhealth.run_feedhealth(instruments, timeout=timeout)
    except TimeoutError as e:
        # A timeout is diagnostic: NT8 down, or the NT8BridgeServer AddOn is not loaded.
        print(json.dumps({"command": "feedhealth", "status": "timeout", "ok": False, "message": str(e)}, indent=2))
        return 1
    except ValueError as e:
        print(json.dumps({"command": "feedhealth", "status": "error", "ok": False, "message": str(e)}, indent=2))
        return 1
    state = ntfeedhealth.parse_feedhealth_response(payload)
    stale = state.stale_feeds(max_age, allow=instruments)
    out = {"command": "feedhealth"}
    out.update(payload)
    out["staleFeeds"] = [f.get("instrument") for f in stale]
    print(json.dumps(out, indent=2))
    # non-zero exit when any watched feed is frozen, so a caller/script can gate on it.
    return 1 if stale else 0


def _feedwatch(instruments: list, grace: float, interval: float, realert: float,
               max_age: float, once: bool) -> int:
    try:
        events = ntfeedwatch.watch(
            instruments, grace_seconds=grace, interval=interval, realert_seconds=realert,
            max_age_seconds=max_age, max_iterations=(1 if once else None),
        )
    except (ValueError, KeyboardInterrupt) as e:
        print(json.dumps({"command": "feedwatch", "status": "stopped", "message": str(e)}, indent=2))
        return 0
    print(json.dumps({"command": "feedwatch", "ok": True, "instruments": instruments, "events": events}, indent=2))
    return 0


def _batch(batch_path: str, timeout: float, pdf=None) -> int:
    try:
        spec = ntbatch.load_batch(batch_path)
    except ntbatch.BatchError as e:
        print(json.dumps({"command": "batch", "ok": False, "error": str(e)}, indent=2))
        return 1
    results = ntbatch.run_batch(spec, timeout=timeout)
    out = {"command": "batch", "ok": True, "runs": results}
    if pdf:
        try:
            out["pdf"] = ntreport.render_batch_pdf(results, pdf)
        except Exception as e:
            out["pdfError"] = str(e)
    print(json.dumps(out, indent=2))
    return 0


def _sweep(config_path, instruments, bars, params_file, timeout, pdf=None) -> int:
    import json as _json
    from pathlib import Path
    base = _json.loads(Path(config_path).read_text(encoding="utf-8"))
    instrs = [s.strip() for s in instruments.split(",") if s.strip()]
    barlist = [s.strip() for s in bars.split(",") if s.strip()]
    paramsets = None
    if params_file:
        paramsets = _json.loads(Path(params_file).read_text(encoding="utf-8"))
    runs = ntsweep.run_sweep(base, instrs, barlist, paramsets=paramsets, timeout=timeout)
    out = {"command": "sweep", "ok": True, "runs": runs}
    if pdf:
        try:
            out["pdf"] = ntreport.render_batch_pdf(runs, pdf)
        except Exception as e:
            out["pdfError"] = str(e)
    print(json.dumps(out, indent=2))
    return 0


def _watchdog(threshold: float, interval: float, exe: str) -> int:
    print(
        json.dumps(
            {"command": "watchdog", "status": "watching", "threshold": threshold,
             "interval": interval, "exe": exe},
            indent=2,
        )
    )
    try:
        ntwatchdog.watch(threshold_sec=threshold, interval_sec=interval, exe=exe)
    except KeyboardInterrupt:
        print(json.dumps({"command": "watchdog", "status": "stopped"}, indent=2))
    return 0


def _nt8_closed_or_refuse(command: str, dry_run_hint: bool = True) -> bool:
    """Writes to NT8's files need NT8 CLOSED: a running NT8 writes its in-memory accounts back at
    shutdown, so the edit would be lost. 'Could not read the process list' counts as running."""
    try:
        ntsimaccount.ensure_nt8_closed()
        return True
    except ntsimaccount.NT8RunningError as e:
        msg = str(e) + (" (add --dry-run to preview)." if dry_run_hint else ".")
        print(json.dumps({"command": command, "ok": False, "status": "refused", "message": msg}, indent=2))
        return False


def _simaccount(args) -> int:
    import sqlite3
    root = ntio.nt8_root()
    cmd = f"simaccount {args.action}"
    try:
        if args.action == "list":
            print(json.dumps({"command": cmd, "ok": True,
                              "accounts": ntsimaccount.list_sim_accounts(root)}, indent=2))
            return 0
        if not args.dry_run and not _nt8_closed_or_refuse(cmd):
            return 3
        fn = ntsimaccount.add_sim_account if args.action == "add" else ntsimaccount.set_sim_account
        res = fn(root, args.name, args.cash, args.commission, args.display_name,
                 dry_run=args.dry_run, ensure_closed=ntsimaccount.ensure_nt8_closed)
    except ntsimaccount.NT8RunningError as e:  # NT8 appeared between the first check and the lock
        print(json.dumps({"command": cmd, "ok": False, "status": "refused", "message": str(e)}, indent=2))
        return 3
    except (ntsimaccount.SimAccountError, sqlite3.Error, OSError, ValueError) as e:
        print(json.dumps({"command": cmd, "ok": False, "status": "error",
                          "message": f"{type(e).__name__}: {e}" if not isinstance(e, ntsimaccount.SimAccountError)
                          else str(e)}, indent=2))
        return 1
    note = None
    if args.action == "set" and "SimulatorInitialCash" in res.get("changed", {}):
        note = "The new starting cash takes effect at the account's next Reset (Accounts tab)."
    wrote = res.get("backup") is not None
    if wrote and ntrestart.process_listed()[0] is not False:
        # NT8 started between the in-lock check and the commit: it may have loaded the old rows.
        note = ((note + " ") if note else "") + ("WARNING: NinjaTrader is running now. It may have "
                "started before the write committed; restart it to be sure it loaded the change.")
    print(json.dumps({"command": cmd, "ok": True, **res,
                      "next": "Start NinjaTrader; the change loads with it." if wrote else None,
                      "note": note}, indent=2))
    return 0


def _commission(args) -> int:
    root = ntio.nt8_root()
    cmd = f"commission {args.action}"
    try:
        if args.action == "list":
            print(json.dumps({"command": cmd, "ok": True,
                              "templates": ntcommission.list_templates(root)}, indent=2))
            return 0
        rates = dict(ntcommission.parse_rate(r) for r in (args.rate or []))
        if args.force and not _nt8_closed_or_refuse(cmd, dry_run_hint=False):
            return 3
        res = ntcommission.add_template(root, args.name, args.base, rates, clear=args.clear, force=args.force)
    except (ntcommission.CommissionError, ValueError) as e:
        print(json.dumps({"command": cmd, "ok": False, "status": "error", "message": str(e)}, indent=2))
        return 1
    except OSError as e:
        print(json.dumps({"command": cmd, "ok": False, "status": "error",
                          "message": f"{type(e).__name__}: {e}"}, indent=2))
        return 1
    print(json.dumps({"command": cmd, "ok": True, **res,
                      "next": "NT8 loads it at the next start; assign it with "
                              "`simaccount add/set --commission`."}, indent=2))
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="nt8bridge", add_help=True)
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("doctor")
    p_pre = sub.add_parser("precheck")
    p_pre.add_argument("--strategy", required=True)
    p_dep = sub.add_parser("deploy")
    # It takes a PATH. --strategy was a misleading name (it reads as a class name); kept as an alias.
    # REQUIRED, but either spelling satisfies it. Making both plain optionals meant `deploy --kind
    # strategy` reached _deploy with strategy=None and died on a TypeError from os.path.exists,
    # trading argparse's clean "one of the arguments is required" for a stack trace.
    g_dep = p_dep.add_mutually_exclusive_group(required=True)
    g_dep.add_argument("--from", dest="strategy", help="source .cs file to stage into bin\\Custom")
    g_dep.add_argument("--strategy", dest="strategy",
                       help="deprecated alias for --from (it is a PATH, not a class name)")
    p_dep.add_argument("--kind", default="strategy")
    p_com = sub.add_parser("compile")
    # NT's compiler always builds the WHOLE tree (same as F5), so there is nothing
    # for --type to scope; the AddOn never reads it. Kept accepted for back-compat.
    p_com.add_argument(
        "--type",
        default="",
        help="accepted for back-compat and ignored — NT compiles the whole tree",
    )
    # A real tree can take well over 30s to compile; the old default turned a healthy
    # compile into a spurious "timeout".
    p_com.add_argument("--timeout", type=float, default=120.0)
    p_rel = sub.add_parser("reload", help="compile AND load it (what F5 does) — DISRUPTIVE")
    p_rel.add_argument("--timeout", type=float, default=240.0)
    p_win = sub.add_parser("windows", help="inventory NT's top-level windows")
    p_win.add_argument("--timeout", type=float, default=30.0)
    p_win.add_argument("--offscreen", action="store_true", help="only windows that look unreachable")
    p_reg = sub.add_parser("regions", help="find/strip DUPLICATED NinjaScript generated regions")
    p_reg.add_argument("--root", default="", help="NT8 user dir (default: auto)")
    p_reg.add_argument("--strip", action="store_true", help="remove them (NT regenerates one)")
    p_reg.add_argument("--all", action="store_true", dest="all_files",
                       help="strip every region, not just duplicated ones")
    p_rst = sub.add_parser("restart", help="restart NinjaTrader (required after reload before a bake)")
    p_rst.add_argument("--task", default=ntrestart.DEFAULT_TASK,
                       help="Scheduled Task to run instead of launching the exe. Create it with "
                            "/IT so it reaches the interactive session (required for UI automation "
                            "from an SSH/session-0 shell).")
    p_rst.add_argument("--exe", default=ntrestart.DEFAULT_EXE,
                       help="NinjaTrader executable to launch. No default: on a box that starts NT "
                            "through a credential-supplying wrapper, the bare exe stops at the "
                            "Welcome screen and a running-check still reads healthy.")
    p_rst.add_argument("--wait", type=float, default=120.0, help="seconds to wait for NT to come back")
    p_rst.add_argument("--stop-timeout", dest="stop_timeout", type=float, default=60.0,
                       help="seconds to wait for NT to stop before giving up (it will NOT launch a "
                            "second instance if the stop fails)")
    p_bt = sub.add_parser("backtest")
    p_bt.add_argument("--config", default=None,
                      help="config.json with the run and its params. Optional: without "
                           "it the tab is run exactly as it stands, which is what a "
                           "preceding `satemplate` leaves behind - the template already "
                           "carries instrument, window and every parameter, and "
                           "restating them here is the drift it exists to remove.")
    p_bt.add_argument("--timeout", type=float, default=120.0)
    p_bt.add_argument("--pdf", nargs="?", const="report.pdf", default=None)
    p_pr = sub.add_parser(
        "playbackrun",
        help="run a strategy through the Playback connection without a click: "
             "connect, attach, arm, play to the data end, tear down. Prints ONE "
             "JSON result; ok only if NowEst reached ToEst AND the baseline was "
             "restored. Failures name the stage, the sub-step and NinjaTrader's "
             "own detail line.")
    p_pr.add_argument("--strategy", required=True, help="strategy class name, e.g. EmptyStrategy")
    p_pr.add_argument("--instrument", required=True, help="e.g. 'MNQ 09-26'")
    p_pr.add_argument("--source", choices=["historical", "marketreplay"], default="historical")
    p_pr.add_argument("--tick-replay", dest="tickreplay", choices=["true", "false"], default="false")
    p_pr.add_argument("--bars-type", dest="barsperiod", choices=["Tick", "Minute", "Wave"], default="Tick")
    p_pr.add_argument("--bars-value", dest="barvalue", default="1")
    # type=: a malformed date is refused here, with the accepted form and the
    # value, before the driver process exists - see _playbackrun_date.
    p_pr.add_argument("--from", dest="from_", required=True, type=_playbackrun_date,
                      help="range start EST, YYYY-MM-DD")
    p_pr.add_argument("--to", dest="to_", required=True, type=_playbackrun_date,
                      help="range end EST, YYYY-MM-DD, inclusive; the same day as "
                           "--from or later")
    p_pr.add_argument("--account", default=None,
                      help="account to run on; default is the playback account "
                           "NinjaTrader names itself. An unknown name stops the run.")
    p_pr.add_argument("--stage-wait", dest="stage_wait", type=int, default=None,
                      help="seconds one ordinary stage may take; the connect and "
                           "Reset stages get 2.5x that. Defaults to the driver's "
                           "10 / 25. Raise it on a box where NinjaTrader is slow "
                           "to reach its provider - a connect that misses the "
                           "budget stops the run, and 25 s is not much when "
                           "another connection is already up.")
    p_pr.add_argument("--template", default=None, help="strategy template name (default: bot defaults)")
    p_pr.add_argument("--name", default=None, help="archive name (default: PB_<strategy>)")
    p_pr.add_argument("--max-wait", dest="maxwait", type=int, default=40,
                      help="play-loop budget in rounds of 30 s on the range end")
    p_pr.add_argument("--nt8-dir", dest="nt8_dir", default=None,
                      help="NinjaTrader data directory this run talks to. Give "
                           "each run its own to keep several apart.")
    p_acct = sub.add_parser("account")
    p_acct.add_argument("--name", default="", help="account name filter, e.g. Sim101 (empty = all)")
    p_acct.add_argument("--timeout", type=float, default=15.0)
    p_perf = sub.add_parser("performance")
    p_perf.add_argument("--name", default="", help="account, e.g. Sim101 (REQUIRED)")
    p_perf.add_argument("--from", dest="from_", default="", help="start date ET YYYY-MM-DD (default: today)")
    p_perf.add_argument("--to", default="", help="end date ET YYYY-MM-DD, inclusive (default: now)")
    p_perf.add_argument("--instrument", default="", help="limit to one instrument, e.g. 'MNQ 09-26'")
    p_perf.add_argument("--timeout", type=float, default=20.0)
    p_perf.add_argument("--pdf", nargs="?", const="performance.pdf", default=None)
    p_pw = sub.add_parser("perfwindow")
    p_pw.add_argument("--name", default="", help="account shown in the open Trade Performance window (empty = all report tabs)")
    p_pw.add_argument("--generate", action="store_true", help="drive the window: set account+date range and click Generate before reading (hands-off)")
    p_pw.add_argument("--from", dest="from_", default="", help="start date ET YYYY-MM-DD (with --generate)")
    p_pw.add_argument("--to", default="", help="end date ET YYYY-MM-DD (with --generate)")
    p_pw.add_argument("--timeout", type=float, default=20.0)
    p_peek = sub.add_parser("peek")
    p_peek.add_argument("--timeout", type=float, default=30.0)
    p_probe = sub.add_parser("probe")
    p_probe.add_argument("--timeout", type=float, default=30.0)
    p_conf = sub.add_parser("configure")
    p_conf.add_argument("--config", required=True, help="config.json with params to apply to the SA tab")
    p_conf.add_argument("--timeout", type=float, default=30.0)
    p_satpl = sub.add_parser("satemplate")
    p_satpl.add_argument("--template", required=True,
                         help="strategy template: a full path to the .xml, or a bare "
                              "name looked up in the strategy's own template folder. "
                              "When it belongs to a different strategy than the tab "
                              "holds, the strategy is selected first - the other order "
                              "silently discards the template.")
    p_satpl.add_argument("--timeout", type=float, default=30.0)
    # optimize / walkforward / multiobjective share one option set with a
    # headless runner: --template --opt --optimizer --fitness --out, and
    # --Name=value for any strategy property. allow_abbrev=False so that an
    # override such as --OptimizationPeriod=10 is never read as an abbreviation.
    for _cmd in ntanalyzerrun.COMMANDS:
        p_ar = sub.add_parser(_cmd, allow_abbrev=False,
                              help=_cmd + " on the SA tab through NinjaTrader's own optimizer")
        p_ar.add_argument("--template", required=True,
                          help="strategy template .xml: full path, or a bare name in the "
                               "strategy's template folder (as satemplate)")
        p_ar.add_argument("--opt", required=True,
                          help='"Name:min:max:step[,...]" - the parameters to search')
        p_ar.add_argument("--optimizer", choices=list(ntanalyzerrun.OPTIMIZERS), default="default")
        p_ar.add_argument("--fitness", default="",
                          help="OptimizationFitness class name(s), e.g. MaxProfitFactor (default: the "
                               "template's); multiobjective needs at least two, comma-separated")
        p_ar.add_argument("--out", default=None,
                          help="copy the CSV files the strategy wrote: <out> for one, <out>_<k><ext> for several")
        p_ar.add_argument("--timeout", type=float, default=ntanalyzerrun.DEFAULT_TIMEOUT,
                          help="seconds to wait for the run (default %d)" % ntanalyzerrun.DEFAULT_TIMEOUT)
        if _cmd == "walkforward":
            p_ar.add_argument("--anchored", action="store_true",
                              help="anchored walk-forward (in-sample windows grow from the start)")
    p_flat = sub.add_parser("flatten")
    p_flat.add_argument("--name", required=True, help="account to flatten, e.g. Sim101 (REQUIRED)")
    p_flat.add_argument("--instrument", default="", help="limit to one instrument, e.g. 'MNQ 06-26' (empty = all)")
    p_flat.add_argument("--timeout", type=float, default=20.0)
    p_watch = sub.add_parser("watch")
    p_watch.add_argument("--name", action="append", required=True, help="account(s) to watch; repeatable")
    p_watch.add_argument("--grace", type=float, default=20.0, help="seconds a position may stay naked before kill")
    p_watch.add_argument("--interval", type=float, default=5.0, help="seconds between scans")
    p_watch.add_argument("--once", action="store_true", help="single scan (no loop) — for testing")
    p_conns = sub.add_parser("connections")
    p_conns.add_argument("--timeout", type=float, default=15.0)
    p_pb = sub.add_parser("playback", help="replay transport state: clock, MOVING?, speed, "
                                           ".nrd coverage on request (--coverage or --instrument)")
    p_pb.add_argument("--instrument", help="scan .nrd coverage for this one instrument only")
    p_pb.add_argument("--coverage", action="store_true",
                      help="scan .nrd coverage for EVERY instrument. Costly: the wide scan reads "
                           "every .nrd on disk and holds the AddOn's poller for minutes "
                           "(measured 2026-08-19: 3-7 min, 35 instruments). Without --coverage "
                           "or --instrument the store is not scanned and coverageScanned is false")
    p_pb.add_argument("--require-ready", action="store_true",
                      help="exit 2 unless the transport is connected, loaded and PARKED (for bake "
                           "scripts). Implies the coverage scan: of --instrument when given, else "
                           "of every instrument")
    p_pb.add_argument("--timeout", type=float, default=30.0)
    p_nts = sub.add_parser("ntstatus", help="is NT running the code on disk? exit 2 if the DLL is newer")
    p_nts.add_argument("--timeout", type=float, default=15.0)
    p_shot = sub.add_parser("screenshot", help="capture a window (or the whole screen) as PNG")
    p_shot.add_argument("--title", help="substring of the window caption (case-insensitive)")
    p_shot.add_argument("--hwnd", type=int, help="exact HWND from `windows`")
    p_shot.add_argument("--out", help="PNG path ON THE NODE (default: NT8Bridge\\result\\shot_<id>.png)")
    p_shot.add_argument("--timeout", type=float, default=30.0)
    p_ws = sub.add_parser("workspace", help="charts, indicators, strategies + enabled state")
    p_ws.add_argument("--strategy", help="assert a strategy matching this fragment is enabled (exit 2 if not)")
    p_ws.add_argument("--timeout", type=float, default=30.0)
    p_strat = sub.add_parser(
        "strategies",
        help="Control Center strategies: read enabled state, or turn them on/off (--enable/--disable)")
    p_strat.add_argument("--enable", action="append", metavar="NAME",
                         help="enable this strategy by EXACT grid name; repeatable")
    p_strat.add_argument("--disable", action="append", metavar="NAME",
                         help="disable this strategy by EXACT grid name; repeatable. Does NOT flatten")
    p_strat.add_argument("--force", action="store_true",
                         help="--disable even when the account has a position or working orders on the instrument")
    p_strat.add_argument("--dry-run", action="store_true",
                         help="report what would be clicked, click nothing")
    p_strat.add_argument("--settle-ms", type=int, default=3000,
                         help="wait this long after clicking before re-reading `state` (default 3000, max 30000)")
    p_strat.add_argument("--strategy", metavar="FRAGMENT",
                         help="assert a strategy matching this fragment has state=Realtime (exit 2 if not)")
    p_strat.add_argument("--timeout", type=float, default=60.0)
    p_ghost = sub.add_parser(
        "ghostorders",
        help="find stuck (ghost) orders; --cancel clears them (preferred), --reset resets a SIMULATION account")
    p_ghost.add_argument("--account", help="limit to this account; REQUIRED for --reset")
    p_ghost.add_argument("--cancel", action="store_true",
                         help="CANCEL the stalled orders on --account (preferred over --reset: it "
                              "reaches CancelPending, which flatten filters out and "
                              "ResetSimulationAccount does not clear)")
    p_ghost.add_argument("--reset", action="store_true",
                         help="reset the named SIMULATION account to clear its ghosts (refused on any other provider)")
    p_ghost.add_argument("--clear-trade-data", action="store_true",
                         help="also wipe the account's trade history (the journal ingests sim fills - off by default)")
    p_ghost.add_argument("--stale-seconds", type=int, default=2,
                         help="how long a transitional order must sit before it counts as a ghost (default 2)")
    p_ghost.add_argument("--include-all", action="store_true",
                         help="also dump EVERY order per account (max 60), not just the flagged ones - "
                              "for when a chart shows a line the ghost predicates do not explain")
    p_ghost.add_argument("--timeout", type=float, default=45.0)
    p_recon = sub.add_parser("reconnect")
    p_recon.add_argument("--name", required=True, help="connection name to reconnect (REQUIRED)")
    p_recon.add_argument("--timeout", type=float, default=30.0)
    p_cwatch = sub.add_parser("connwatch")
    p_cwatch.add_argument("--name", action="append", required=True, help="connection(s) to guard; repeatable")
    p_cwatch.add_argument("--grace", type=float, default=20.0, help="seconds a connection may stay dropped before reconnect")
    p_cwatch.add_argument("--interval", type=float, default=10.0, help="seconds between scans")
    p_cwatch.add_argument("--max-attempts", type=int, default=5, help="reconnect attempts before giving up (per drop)")
    p_cwatch.add_argument("--once", action="store_true", help="single scan (no loop) — for testing")
    p_fh = sub.add_parser("feedhealth")
    p_fh.add_argument("--instrument", action="append", required=True, help="instrument full name, e.g. 'MNQ 09-26'; repeatable")
    p_fh.add_argument("--max-age", type=float, default=10.0, help="seconds since last tick before a connected feed is called frozen")
    p_fh.add_argument("--timeout", type=float, default=15.0)
    p_fw = sub.add_parser("feedwatch")
    p_fw.add_argument("--instrument", action="append", required=True, help="instrument(s) to watch for a frozen feed; repeatable")
    p_fw.add_argument("--grace", type=float, default=20.0, help="seconds a feed may read stale before the first alert")
    p_fw.add_argument("--interval", type=float, default=5.0, help="seconds between scans")
    p_fw.add_argument("--realert", type=float, default=30.0, help="seconds between repeat alerts while a feed stays frozen")
    p_fw.add_argument("--max-age", type=float, default=10.0, help="seconds since last tick = frozen")
    p_fw.add_argument("--once", action="store_true", help="single scan (no loop) — for testing")
    p_out = sub.add_parser("output", help="read NT8's Output 1/2 (Print) — tail, follow, grep")
    p_out.add_argument("action", nargs="?", choices=("enable", "disable", "status"),
                       help="omit to READ; enable/disable toggle the tee (no NT8 reload)")
    p_out.add_argument("--tab", type=int, choices=(1, 2), default=1, help="Output tab (default 1)")
    p_out.add_argument("--tail", type=int, default=None, help="last N records (default 100)")
    p_out.add_argument("--follow", action="store_true", help="stream new records as they arrive")
    p_out.add_argument("--since", help="ISO timestamp, HH:MM (UTC — NOT local), or 30s/10m/2h")
    p_out.add_argument("--grep", help="regex over the message text (gap markers always shown)")
    p_out.add_argument("--json", action="store_true", help="emit raw records instead of text")
    p_batch = sub.add_parser("batch")
    p_batch.add_argument("--batch", required=True)
    p_batch.add_argument("--timeout", type=float, default=120.0)
    p_batch.add_argument("--pdf", nargs="?", const="batch_report.pdf", default=None)
    p_sweep = sub.add_parser("sweep")
    p_sweep.add_argument("--config", required=True, help="base config.json (strategy template + base params)")
    p_sweep.add_argument("--instruments", required=True, help="comma list, e.g. 'MNQ 09-26,MES 09-26'")
    p_sweep.add_argument("--bars", required=True, help="comma list of <BarsPeriodType>:<Value>, e.g. 'Minute:1,Minute:5'")
    p_sweep.add_argument("--params-file", dest="params_file", default=None, help="optional JSON list of {label,params} to cross")
    p_sweep.add_argument("--timeout", type=float, default=120.0)
    p_sweep.add_argument("--pdf", nargs="?", const="sweep_report.pdf", default=None)
    p_wd = sub.add_parser("watchdog")
    p_wd.add_argument("--threshold", type=float, default=60.0)
    p_wd.add_argument("--interval", type=float, default=10.0)
    p_wd.add_argument("--exe", default=ntwatchdog.NT8_EXE_DEFAULT)
    p_cs = sub.add_parser("chartseries")
    p_cs.add_argument("--instrument", default="", help="new instrument, e.g. 'MES 09-26' (omit to keep current)")
    p_cs.add_argument("--bars-type", dest="bars_type", default="", help="BarsPeriodType, e.g. Minute/Second/Tick/Day/Range/Renko/Volume")
    p_cs.add_argument("--bars-value", dest="bars_value", type=int, default=None, help="period value, e.g. 5")
    p_cs.add_argument("--bars-value2", dest="bars_value2", type=int, default=None, help="2nd bar value for custom types (e.g. NinzaRenko reversal)")
    p_cs.add_argument("--bars-base-value", dest="bars_base_value", type=int, default=None, help="3rd bar value (BaseBarsPeriodValue) for UniRenko-style types (Open Offset)")
    p_cs.add_argument("--on-instrument", dest="on_instrument", default="", help="target the chart showing this instrument")
    p_cs.add_argument("--on-title", dest="on_title", default="", help="target the chart with this window/tab title")
    p_cs.add_argument("--force", action="store_true", help="override the safety guard (enabled strategy / open position)")
    p_cs.add_argument("--timeout", type=float, default=30.0)

    p_hd = sub.add_parser("histdump")
    p_hd.add_argument("--instrument", required=True, help="instrument name or glob, e.g. 'MNQ*' or 'MNQ 03-25'")
    p_hd.add_argument("--out", required=True, help="output root, e.g. ./out/MNQ_TICK")
    p_hd.add_argument("--replay-dir", dest="replay_dir", default="", help="db/replay dir (default: <NT8>/db/replay)")
    p_hd.add_argument("--mode", default="depth", choices=["depth"], help="export mode (v1: depth only)")
    p_hd.add_argument("--parquet", action="store_true", help="also write a parquet beside each CSV")
    p_hd.add_argument("--force", action="store_true", help="re-export dates that already have a CSV")
    p_hd.add_argument("--validate-only", dest="validate_only", action="store_true", help="(--nt8) run the CSV equivalence gate and stop")
    p_hd.add_argument("--nt8", action="store_true", help="use the legacy NT8 DumpMarketDepth CSV engine (needs NinjaTrader)")
    p_hd.add_argument("--levels", nargs="+", choices=["L1", "L2"], default=["L1", "L2"], help="offline: record levels to write (default both)")
    p_hd.add_argument("--validate", action="store_true", help="offline: decode + diff vs a fresh NT8 dump (needs NinjaTrader); writes nothing")
    p_hd.add_argument("--timeout", type=float, default=300.0, help="seconds per date export")

    p_hg = sub.add_parser("histget")
    p_hg.add_argument("--instrument", required=True, help="instrument full name, e.g. 'MNQ 09-26'")
    p_hg.add_argument("--from", dest="from_", required=True, help="start date YYYYMMDD (ET)")
    p_hg.add_argument("--to", required=True, help="end date YYYYMMDD inclusive (ET)")
    p_hg.add_argument("--no-skip-existing", dest="no_skip_existing", action="store_true", help="re-download dates that already have a .nrd")
    p_hg.add_argument("--force", action="store_true", help="force re-download + overwrite dates that already have a .nrd (alias of --no-skip-existing)")
    p_hg.add_argument("--replay-dir", dest="replay_dir", default="", help="db/replay dir (default: <NT8>/db/replay)")
    p_hg.add_argument("--timeout", type=float, default=600.0, help="AddOn wait per date, seconds (heavy MNQ days run 300-460s)")

    p_sim = sub.add_parser("simaccount", help="list/add/edit sim accounts (writes need NT8 CLOSED)")
    sim_sub = p_sim.add_subparsers(dest="action", required=True)
    sim_sub.add_parser("list", help="sim accounts + starting cash + commission (read-only, NT8 may run)")
    for act in ("add", "set"):
        sp = sim_sub.add_parser(act)
        sp.add_argument("--name", required=True, help="account name, e.g. SimNew")
        sp.add_argument("--cash", type=float, required=(act == "add"), default=None,
                        help="starting balance (SimulatorInitialCash)")
        sp.add_argument("--commission", default=None,
                        help="commission template name; 'none' = no template. add defaults to Sim101's")
        sp.add_argument("--display-name", dest="display_name", default=None)
        sp.add_argument("--dry-run", dest="dry_run", action="store_true", help="show what would be written")
    p_comm = sub.add_parser("commission", help="list/create commission templates")
    comm_sub = p_comm.add_subparsers(dest="action", required=True)
    comm_sub.add_parser("list")
    ca = comm_sub.add_parser("add")
    ca.add_argument("--name", required=True, help="new template name (= file name)")
    ca.add_argument("--from", dest="base", required=True, help="existing template to copy")
    ca.add_argument("--rate", action="append", help="SYMBOL=PER_CONTRACT, repeatable (e.g. MNQ=0.5)")
    ca.add_argument("--clear", action="store_true", help="drop the base template's rates first")
    ca.add_argument("--force", action="store_true", help="overwrite an existing template (NT8 must be closed)")

    if not argv:
        print(CAPABILITY)
        return 0

    if argv[0] in ntanalyzerrun.COMMANDS:
        args, extra = parser.parse_known_args(argv)
        return _analyzerrun(args, extra)
    args = parser.parse_args(argv)
    if args.command == "doctor":
        return _doctor()
    if args.command == "precheck":
        return _precheck(args.strategy)
    if args.command == "deploy":
        return _deploy(args.strategy, args.kind)
    if args.command == "compile":
        return _compile(args.type, args.timeout)
    if args.command == "reload":
        return _reload(args.timeout)
    if args.command == "windows":
        return _windows(args.timeout, args.offscreen)
    if args.command == "regions":
        return _regions(args.root, args.strip, args.all_files)
    if args.command == "restart":
        return _restart(args.task, args.exe, args.wait, args.stop_timeout)
    if args.command == "playbackrun":
        # The order check needs both dates, which `type=` sees one at a time.
        # Same refusal as a malformed date: usage line, exit 2, no driver.
        from nt8bridge import playback_run as ntplaybackrun  # deferred, see _playbackrun_date
        order = ntplaybackrun.date_order_error(args.from_, args.to_)
        if order:
            p_pr.error(order)
        return _playbackrun(args)
    if args.command == "backtest":
        return _backtest(args.config, args.timeout, args.pdf)
    if args.command == "account":
        return _account(args.name, args.timeout)
    if args.command == "performance":
        return _performance(args.name, args.from_, args.to, args.instrument, args.timeout, args.pdf)
    if args.command == "perfwindow":
        # generating drives a server fetch + report rebuild -> allow more time by default.
        to_ = args.timeout if args.timeout != 20.0 else (200.0 if args.generate else 20.0)
        return _perfwindow(args.name, args.generate, args.from_, args.to, to_)
    if args.command == "peek":
        return _peek(args.timeout)
    if args.command == "probe":
        return _probe(args.timeout)
    if args.command == "configure":
        return _configure(args.config, args.timeout)
    if args.command == "satemplate":
        return _satemplate(args.template, args.timeout)
    if args.command == "flatten":
        return _flatten(args.name, args.instrument, args.timeout)
    if args.command == "watch":
        return _watch(args.name, args.grace, args.interval, args.once)
    if args.command == "connections":
        return _connections(args.timeout)
    if args.command == "playback":
        return _playback(args.instrument, args.coverage, args.timeout, args.require_ready)
    if args.command == "ntstatus":
        return _ntstatus(args.timeout)
    if args.command == "screenshot":
        return _screenshot(args.title, args.hwnd, args.out, args.timeout)
    if args.command == "workspace":
        return _workspace(args.strategy, args.timeout)
    if args.command == "strategies":
        return _strategies(args)
    if args.command == "ghostorders":
        return _ghostorders(args)
    if args.command == "reconnect":
        return _reconnect(args.name, args.timeout)
    if args.command == "connwatch":
        return _connwatch(args.name, args.grace, args.interval, args.max_attempts, args.once)
    if args.command == "output":
        return _output(args)
    if args.command == "feedhealth":
        return _feedhealth(args.instrument, args.max_age, args.timeout)
    if args.command == "feedwatch":
        return _feedwatch(args.instrument, args.grace, args.interval, args.realert, args.max_age, args.once)
    if args.command == "batch":
        return _batch(args.batch, args.timeout, args.pdf)
    if args.command == "sweep":
        return _sweep(args.config, args.instruments, args.bars, args.params_file, args.timeout, args.pdf)
    if args.command == "watchdog":
        return _watchdog(args.threshold, args.interval, args.exe)
    if args.command == "chartseries":
        return _chartseries(args)
    if args.command == "histdump":
        return _histdump(args)
    if args.command == "histget":
        return _histget(args)
    if args.command == "simaccount":
        return _simaccount(args)
    if args.command == "commission":
        return _commission(args)
    print(CAPABILITY)
    return 0
