"""commission — list and create NT8 commission templates (`templates/Commission/<Name>.xml`).

A template is plain XML:
  <Name>                          must equal the file stem; accounts refer to it by this name
  <ByInstrumentType>              9 <InstrumentCommission> defaults, one per InstrumentType 0..8
                                  (0=Future, 1=Stock, 2=Index, 3=Option, 4=Forex, 5=Cfd, ...)
  <MasterInstrumentsSerializable> per-symbol overrides, one <string> each:
                                  SYM|InstrumentType|?|Fee|Minimum|PerUnit
  <Version>

Only these per-symbol fields are confirmed from NT8's own templates: field 1 is the InstrumentType
(Forex lines carry 4, futures 0), field 4 the minimum, and field 5 the per-contract rate. Field 2 is
always 0 in shipped futures templates. New symbols are written in NT8's futures form
`SYM|0|0|0|0|rate`; use this for futures only. Changing an existing symbol rewrites only its last
field. A non-zero minimum on that line is kept, and the result lists it under `minimumsKept`.

`add` copies an existing template rather than writing one from nothing, so whatever NT8 expects in
the parts this tool doesn't edit stays as NT8 wrote it. NT8 loads templates at startup: a new file
appears in NT8's commission lists after the next start. Writing a NEW file while NT8 runs is
expected to be harmless, but that is unverified. Overwriting an existing one (--force) is refused
while NT8 runs, backs the old file up first, and replaces it atomically.
"""
from __future__ import annotations

import math
import os
import re
import shutil
import time
import xml.etree.ElementTree as ET
from pathlib import Path

BAD_NAME_CHARS = re.compile(r'[\\/:*?"<>|]')
SYMBOL_RE = re.compile(r"^[A-Z0-9_.\-]{1,32}$")


class CommissionError(Exception):
    pass


def template_dir(root: Path) -> Path:
    return Path(root) / "templates" / "Commission"


def _num(s: str) -> float:
    try:
        return float(s)
    except ValueError:
        return 0.0


def _commission_el(tree: ET.ElementTree, path: Path) -> ET.Element:
    c = tree.getroot().find("Commission")
    if c is None or c.find("Name") is None:
        raise CommissionError(f"{path} is not an NT8 commission template (no <Commission>/<Name>)")
    return c


def _parse(path: Path) -> ET.ElementTree:
    try:
        return ET.parse(path)
    except ET.ParseError as e:
        raise CommissionError(f"{path} is not valid XML: {e}") from None


def read_template(path: Path) -> dict:
    c = _commission_el(_parse(path), path)
    rates: dict[str, float] = {}
    for s in c.findall("MasterInstrumentsSerializable/string"):
        parts = (s.text or "").split("|")
        if len(parts) >= 2:
            rates[parts[0]] = _num(parts[-1])
    type_rates = [_num(ic.findtext("PerUnit", "0")) for ic in c.findall("ByInstrumentType/InstrumentCommission")]
    return {"name": c.findtext("Name"), "file": str(path), "rates": rates, "typeRates": type_rates,
            "version": c.findtext("Version")}


def list_templates(root: Path) -> list[dict]:
    return [read_template(p) for p in sorted(template_dir(root).glob("*.xml"))]


def parse_rate(spec: str) -> tuple[str, float]:
    """'MNQ=0.5' -> ('MNQ', 0.5). Symbol is the master instrument (no contract month)."""
    if "=" not in spec:
        raise ValueError(f"rate '{spec}' must look like SYMBOL=PER_CONTRACT, e.g. MNQ=0.5")
    sym, val = spec.split("=", 1)
    sym = sym.strip().upper()
    if not SYMBOL_RE.match(sym):
        raise ValueError(f"bad symbol in rate '{spec}'")
    try:
        rate = float(val)
    except ValueError:
        raise ValueError(f"bad number in rate '{spec}'") from None
    if not math.isfinite(rate) or rate < 0:
        raise ValueError(f"rate must be a finite number >= 0 in '{spec}'")
    return sym, rate


def _fmt(x: float) -> str:
    return format(x, ".15g")  # no silent rounding (":g" keeps only 6 significant digits)


def add_template(root: Path, name: str, base: str, rates: dict[str, float] | None = None,
                 clear: bool = False, force: bool = False) -> dict:
    if not name or not name.strip() or BAD_NAME_CHARS.search(name) or name != name.strip():
        raise CommissionError(f"invalid template name '{name}' (it becomes a file name)")
    d = template_dir(root)
    have = {p.stem: p for p in d.glob("*.xml")}
    if base not in have:  # exact match: Windows paths ignore case, NT8 template names don't
        near = [h for h in have if h.lower() == base.lower()]
        hint = f" Did you mean '{near[0]}'?" if near else ""
        raise CommissionError(f"no commission template '{base}' in {d}.{hint} Have: {sorted(have)}")
    src = have[base]
    same = [h for h in have if h.lower() == name.lower()]
    if same and same[0] != name:
        raise CommissionError(f"template '{same[0]}' exists with different case; "
                              "Windows would overwrite it while renaming it. Pick another name.")
    dst = d / f"{name}.xml"
    if dst.exists() and not force:
        raise CommissionError(f"template '{name}' already exists ({dst}); pass --force to overwrite")

    tree = _parse(src)
    c = _commission_el(tree, src)
    c.find("Name").text = name
    if clear:
        for ic in c.findall("ByInstrumentType/InstrumentCommission"):
            for tag in ("Fee", "Minimum", "PerUnit"):
                el = ic.find(tag)
                if el is not None:
                    el.text = "0"
    mis = c.find("MasterInstrumentsSerializable")
    if mis is None:
        mis = ET.SubElement(c, "MasterInstrumentsSerializable")
    if clear:
        for s in list(mis):
            mis.remove(s)
    wanted = dict(rates or {})
    done: set[str] = set()
    minimums_kept: dict[str, float] = {}
    for s in mis.findall("string"):  # every line for a symbol, in case a template repeats one
        parts = (s.text or "").split("|")
        sym = parts[0].upper() if parts else ""
        if sym in wanted and len(parts) >= 2:
            parts[-1] = _fmt(wanted[sym])
            s.text = "|".join(parts)
            done.add(sym)
            if len(parts) >= 6 and _num(parts[4]) != 0:
                minimums_kept[parts[0]] = _num(parts[4])
    for sym, rate in wanted.items():
        if sym not in done:
            ET.SubElement(mis, "string").text = f"{sym}|0|0|0|0|{_fmt(rate)}"

    # ElementTree drops the unused xmlns:xsd/xsi declarations on <Commission>; XmlSerializer does
    # not need them (no element uses either prefix). Keep NT8's 2-space indented layout.
    ET.indent(tree, space="  ")
    backup = None
    if dst.exists():
        t = time.time()
        stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(t)) + f"-{int(t % 1 * 1e6):06d}"
        backup = dst.with_name(f"{dst.name}.bak-{stamp}")
        if backup.exists():
            raise CommissionError(f"backup {backup} already exists; not overwriting it")
        shutil.copy2(dst, backup)
    tmp = dst.with_name(dst.name + ".tmp")  # not *.xml, so NT8 never loads a half-written file
    tree.write(tmp, encoding="utf-8", xml_declaration=True)
    os.replace(tmp, dst)
    info = {k: v for k, v in read_template(dst).items() if k != "file"}
    return {"path": str(dst), "base": base, "backup": str(backup) if backup else None,
            "minimumsKept": minimums_kept, **info}
