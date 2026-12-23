import json
from pathlib import Path

import pytest

from nt8bridge import cli
from nt8bridge import commission as cm

BASE = """<?xml version="1.0" encoding="utf-8"?>
<NinjaTrader>
  <Commission xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
    <Name>Base Template</Name>
    <ByInstrumentType>
{types}
    </ByInstrumentType>
    <MasterInstrumentsSerializable>
      <string>MNQ|0|0|0|0|0.5</string>
      <string>XRP|0|0|0|1.22|1.22</string>
      <string>MNQ|0|0|0|0|0.5</string>
    </MasterInstrumentsSerializable>
    <Version>-3156</Version>
  </Commission>
</NinjaTrader>
""".format(types="\n".join(
    "      <InstrumentCommission><Currency>UsDollar</Currency><Fee>0</Fee>"
    f"<Minimum>0</Minimum><PerUnit>{1.5 if i == 0 else 0}</PerUnit></InstrumentCommission>"
    for i in range(9)))


@pytest.fixture
def root(tmp_path: Path) -> Path:
    d = tmp_path / "templates" / "Commission"
    d.mkdir(parents=True)
    (d / "Base Template.xml").write_text(BASE, encoding="utf-8")
    return tmp_path


def _tdir(root):
    return root / "templates" / "Commission"


def test_list_reads_name_and_rates(root):
    (t,) = cm.list_templates(root)
    assert t["name"] == "Base Template"
    assert t["rates"] == {"MNQ": 0.5, "XRP": 1.22}


def test_add_copies_base_renames_and_sets_rates(root):
    res = cm.add_template(root, "My Sim", base="Base Template", rates={"MNQ": 0.62, "ES": 2.25})
    path = Path(res["path"])
    assert path.name == "My Sim.xml" and res["backup"] is None
    t = cm.read_template(path)
    assert t["name"] == "My Sim"
    assert t["rates"] == {"MNQ": 0.62, "XRP": 1.22, "ES": 2.25}
    text = path.read_text(encoding="utf-8")
    assert text.count("<string>MNQ|0|0|0|0|0.62</string>") == 2   # a repeated symbol: every line updated
    assert "<string>ES|0|0|0|0|2.25</string>" in text            # new line in NT8's futures form
    assert "<string>XRP|0|0|0|1.22|1.22</string>" in text        # untouched line keeps its fields
    assert "<Version>-3156</Version>" in text
    assert not list(_tdir(root).glob("*.tmp"))


def test_add_reports_kept_minimum(root):
    res = cm.add_template(root, "Cheap XRP", base="Base Template", rates={"XRP": 0.5})
    assert res["minimumsKept"] == {"XRP": 1.22}


def test_add_keeps_precision(root):
    res = cm.add_template(root, "Precise", base="Base Template", rates={"MNQ": 1.23456789})
    assert res["rates"]["MNQ"] == 1.23456789


def test_add_clear_drops_base_rates(root):
    res = cm.add_template(root, "Only ES", base="Base Template", rates={"ES": 2.0}, clear=True)
    t = cm.read_template(Path(res["path"]))
    assert t["rates"] == {"ES": 2.0}
    assert t["typeRates"] == [0.0] * 9  # per-instrument-type defaults zeroed too


def test_add_refuses_existing_without_force(root):
    with pytest.raises(cm.CommissionError, match="already exists"):
        cm.add_template(root, "Base Template", base="Base Template")


def test_force_backs_up_and_replaces(root):
    res = cm.add_template(root, "Base Template", base="Base Template", rates={"MNQ": 9}, force=True)
    assert Path(res["backup"]).read_text(encoding="utf-8") == BASE
    assert res["rates"]["MNQ"] == 9


def test_force_refuses_case_only_rename(root):
    with pytest.raises(cm.CommissionError, match="different case"):
        cm.add_template(root, "base template", base="Base Template", force=True)
    assert cm.read_template(_tdir(root) / "Base Template.xml")["name"] == "Base Template"


@pytest.mark.parametrize("base,msg", [("Missing", "no commission template"),
                                      ("base template", "Did you mean 'Base Template'")])
def test_add_unknown_base(root, base, msg):
    with pytest.raises(cm.CommissionError, match=msg):
        cm.add_template(root, "X", base=base)


def test_add_rejects_broken_base(root):
    (_tdir(root) / "Broken.xml").write_text("<NinjaTrader><Commission/></NinjaTrader>", encoding="utf-8")
    with pytest.raises(cm.CommissionError, match="not an NT8 commission template"):
        cm.add_template(root, "X", base="Broken")


@pytest.mark.parametrize("bad", ["a/b", "x:y", "", "  "])
def test_add_rejects_bad_names(root, bad):
    with pytest.raises(cm.CommissionError, match="invalid template name"):
        cm.add_template(root, bad, base="Base Template")


@pytest.mark.parametrize("spec,expected", [("MNQ=0.5", ("MNQ", 0.5)), ("es=2", ("ES", 2.0))])
def test_parse_rate(spec, expected):
    assert cm.parse_rate(spec) == expected


@pytest.mark.parametrize("spec", ["MNQ", "MNQ=", "=1", "MNQ=-1", "MNQ=abc", "M|Q=1", "MNQ=inf", "MNQ=nan"])
def test_parse_rate_rejects(spec):
    with pytest.raises(ValueError):
        cm.parse_rate(spec)


# ---- CLI ---------------------------------------------------------------------------------------

def _run(monkeypatch, capsys, root, argv, listed=False):
    monkeypatch.setenv("NT8_DIR", str(root))
    monkeypatch.setattr(cli.ntrestart, "process_listed", lambda: (listed, "stub"))
    rc = cli.main(argv)
    return rc, json.loads(capsys.readouterr().out)


def test_cli_add_new_template_allowed_while_running(monkeypatch, capsys, root):
    rc, out = _run(monkeypatch, capsys, root, ["commission", "add", "--name", "New", "--from", "Base Template",
                                               "--rate", "MNQ=0.62"], listed=True)
    assert rc == 0 and out["rates"]["MNQ"] == 0.62


@pytest.mark.parametrize("listed", [True, None])
def test_cli_force_refused_unless_nt8_closed(monkeypatch, capsys, root, listed):
    rc, out = _run(monkeypatch, capsys, root, ["commission", "add", "--name", "Base Template", "--from",
                                               "Base Template", "--force"], listed)
    assert rc == 3 and out["status"] == "refused" and "--dry-run" not in out["message"]
    assert (_tdir(root) / "Base Template.xml").read_text(encoding="utf-8") == BASE


def test_cli_bad_rate_is_json_error(monkeypatch, capsys, root):
    rc, out = _run(monkeypatch, capsys, root, ["commission", "add", "--name", "X", "--from", "Base Template",
                                               "--rate", "MNQ=inf"])
    assert rc == 1 and out["status"] == "error"


def test_cli_list(monkeypatch, capsys, root):
    rc, out = _run(monkeypatch, capsys, root, ["commission", "list"], listed=True)
    assert rc == 0 and out["templates"][0]["name"] == "Base Template"
