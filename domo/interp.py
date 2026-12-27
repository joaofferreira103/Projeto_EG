"""Simulador: corre um programa Domo com uma sequência de eventos.

Segue a semântica de execução de docs/DECISOES.md (S1 a S10). Em resumo:
- um evento avalia logo as guardas de todas as suas regras e põe as execuções numa fila;
- as regras do mesmo evento entram por prioridade crescente, para a mais alta escrever no fim;
- cada execução corre até acabar ou chegar a um `wait`; só depois se passa à seguinte;
- escrever numa propriedade um valor diferente é um evento `change`;
- um erro (divisão por zero, valor fora do intervalo) para só essa execução.

As regras `at` e `every` são disparadas pelo relógio. Os sensores, os sinais e as mudanças
feitas à mão vêm do cenário, um acontecimento por linha:

    // comentário
    07:30 signal Floor1.Hall.door.opened
    08:00 set Floor2.Bedroom.probe.value = 27.5
    23:30 end

Uma hora menor que a da linha anterior passa para o dia seguinte. A simulação começa às 00:00
e acaba em `end` ou, se não houver, no último acontecimento. As propriedades começam em
false/0; `set` às 00:00 dá outro estado inicial.

Uso: python -m domo.interp ficheiro.domo cenario.txt
"""
import heapq
import re
from collections import deque
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

from . import ast as A
from .cfg import build_cfgs
from .constants import apply, coerce
from .interaction import build_interaction
from .locations import Loc, Locator
from .pretty import real, string
from .semantic import DEVICE_CATALOG

DAY = 24 * 3600
MAX_CASCADE = 1000          # execuções no mesmo instante; acima disto assume-se um ciclo de regras
DEFAULTS = {"bool": False, "int": 0, "real": 0.0}
CLOCK, RESUME, OUTSIDE = range(3)       # ordem de acontecimentos no mesmo segundo


class DomoRuntimeError(Exception):
    """Erro durante a execução de uma regra."""


class ScenarioError(Exception):
    """Cenário mal escrito ou que não corresponde ao programa."""


@dataclass(frozen=True)
class Happening:
    """Acontecimento vindo de fora: um sinal (value None) ou uma propriedade que muda."""
    time: int                   # segundos desde o início
    loc: Loc
    value: object = None


@dataclass(frozen=True)
class Entry:
    """Linha do registo: o que se observa na casa."""
    time: int
    kind: str                   # signal set write notify error
    text: str
    unit: str = ""

    def __str__(self):
        day, t = divmod(self.time, DAY)
        clock = f"{t // 3600:02d}:{t % 3600 // 60:02d}:{t % 60:02d}"
        return (f"+{day}d " if day else "") + f"{clock}  {self.unit or '(exterior)':<28} {self.text}"


def show(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        try:
            return real(value)
        except ValueError:
            return repr(value)
    return string(value) if isinstance(value, str) else str(value)


def compute(op: str, a, b):
    """a op b durante a execução. A divisão inteira arredonda para zero (S9)."""
    try:
        if op in ("/", "%"):
            if b == 0:
                raise DomoRuntimeError("divisão por zero")
            if isinstance(a, int) and isinstance(b, int):
                q = abs(a) // abs(b)
                q = q if (a < 0) == (b < 0) else -q
                return q if op == "/" else a - b * q
            return a / b
        if op in ("+", "-", "*"):
            return {"+": a.__add__, "-": a.__sub__, "*": a.__mul__}[op](b) if type(a) is type(b) \
                else apply(op, float(a), float(b))
        return apply(op, a, b)
    except OverflowError:
        raise DomoRuntimeError("número demasiado grande")


class Execution:
    """Uma execução de uma regra: um gerador que devolve os segundos de cada `wait`."""

    def __init__(self, house: "House", rule: A.Rule):
        self.house, self.rule = house, rule
        self.locals: Dict[object, object] = {}      # variáveis locais e dispositivo de cada for
        self.steps = self.block(rule.body)

    def device(self, sym):
        return self.locals.get(sym, sym)

    def evaluate(self, e: A.Expr):
        if isinstance(e, (A.IntLit, A.RealLit, A.StrLit, A.BoolLit)):
            return e.value
        if isinstance(e, A.TimeLit):
            return e.minutes
        if isinstance(e, A.Now):
            return self.house.time % DAY // 60
        if isinstance(e, A.Ref):
            if e.kind == "property":
                return self.house.state[Loc(self.device(e.symbol), e.member)]
            return self.locals[e.symbol] if e.symbol in self.locals else self.house.state[Loc(e.symbol)]
        if isinstance(e, A.Unary):
            v = self.evaluate(e.operand)
            return (not v) if e.op == "not" else -v
        a = self.evaluate(e.left)
        if e.op in ("and", "or"):                   # o lado direito só se avalia se for preciso (S10)
            return a if a == (e.op == "or") else self.evaluate(e.right)
        return compute(e.op, a, self.evaluate(e.right))

    def block(self, b: A.Block):
        for s in b.stmts:
            yield from self.stmt(s)

    def stmt(self, s: A.Stmt):
        if self.house.observer:
            self.house.observer(s, self)
        if isinstance(s, A.VarDecl):
            self.locals[s.sym] = coerce(self.evaluate(s.init), s.var_type)
        elif isinstance(s, A.Assign):
            value = coerce(self.evaluate(s.value), s.target.res.type_name)
            if s.target.kind == "property":
                self.write(self.device(s.target.symbol), s.target.member, value)
            elif s.target.symbol in self.locals:
                self.locals[s.target.symbol] = value
            else:
                self.house.state[Loc(s.target.symbol)] = value
        elif isinstance(s, A.Command):
            args = [self.evaluate(a) for a in s.args]
            dev = self.device(s.target.symbol)
            if args:
                check_range(dev, s.target.member, args[0])
            for prop, effect in DEVICE_CATALOG[dev.type_name]["effects"][s.target.member].items():
                old = self.house.state[Loc(dev, prop)]
                self.write(dev, prop, (not old) if effect == "toggle" else args[0] if effect == "arg" else effect)
        elif isinstance(s, A.If):
            if self.evaluate(s.cond):
                yield from self.block(s.then)
            elif isinstance(s.orelse, A.If):
                yield from self.stmt(s.orelse)
            elif s.orelse is not None:
                yield from self.block(s.orelse)
        elif isinstance(s, A.Repeat):
            for _ in range(self.evaluate(s.count)):
                yield from self.block(s.body)
        elif isinstance(s, A.For):
            for d in self.house.locator.members[s.group.symbol]:
                self.locals[s.sym] = d
                yield from self.block(s.body)
        elif isinstance(s, A.Wait):
            yield s.duration.seconds
        elif isinstance(s, A.Notify):
            self.house.record("notify", f"notify {string(s.message)}", self.house.names[self.rule.sym])
        elif isinstance(s, A.Activate):
            yield from self.block(self.house.scenes[s.scene.symbol].body)

    def write(self, dev, prop: str, value):
        check_range(dev, prop, value)
        self.house.write(Loc(dev, prop), value, self.house.names[self.rule.sym])


def check_range(dev, member: str, value):
    limits = DEVICE_CATALOG[dev.type_name].get("ranges", {}).get(member)
    if limits and not limits[0] <= value <= limits[1]:
        raise DomoRuntimeError(f"'{member}' aceita valores de {limits[0]} a {limits[1]}, mas recebeu {show(value)}")


class House:
    """Estado da casa e relógio. observer(instrução, execução) é chamado antes de cada instrução."""

    def __init__(self, program: A.Program, observer: Optional[Callable] = None, reverse_ties: bool = False):
        self.locator = Locator(program)
        pcfg = build_cfgs(program)
        self.observer = observer
        self.names = {c.decl.sym: name for name, c in pcfg.units.items()}
        self.scenes = {c.decl.sym: c.decl for c in pcfg.units.values() if c.kind == "scene"}
        self.time, self.log = 0, []         # type: int, List[Entry]
        self.ready: deque = deque()
        self.agenda: list = []
        self._seq = 0
        self._cascade = 0

        # evento -> regras, da prioridade mais baixa para a mais alta (S1); empates pela ordem do texto
        self.rules: Dict[tuple, List[A.Rule]] = {}
        for name, t in build_interaction(program, pcfg).triggers.items():
            self.rules.setdefault((t.kind, t.key), []).append(pcfg.units[name].decl)
        for rules in self.rules.values():
            if reverse_ties:
                rules.reverse()
            rules.sort(key=lambda r: r.priority or 0)

        self.state: Dict[Loc, object] = {}
        self.devices = {}
        globals_ = {d.sym: d for d in program.walk() if isinstance(d, A.VarDecl) and not Loc(d.sym).is_local}
        for d in program.walk():
            if isinstance(d, A.Device):
                self.devices[d.sym.qualname] = d.sym
                for prop, (type_name, _) in DEVICE_CATALOG[d.device_type]["props"].items():
                    self.state[Loc(d.sym, prop)] = DEFAULTS[type_name]
        init = Execution(self, A.Rule("", None, None, None, A.Block([])))

        def initialise(d):                  # a ordem das declarações numa zona é livre
            if Loc(d.sym) not in self.state:
                for r in A.walk(d.init):
                    if isinstance(r, A.Ref):
                        initialise(globals_[r.symbol])
                self.state[Loc(d.sym)] = coerce(init.evaluate(d.init), d.var_type)
        for d in globals_.values():
            initialise(d)

    def record(self, kind: str, text: str, unit: str = ""):
        self.log.append(Entry(self.time, kind, text, unit))

    # ------------------------------------------------------------ eventos

    def write(self, loc: Loc, value, unit: str = ""):
        old = self.state[loc]
        self.state[loc] = value
        self.record("write" if unit else "set", f"{loc} = {show(value)}" + ("" if value != old else "  (já estava)"), unit)
        if value != old:                    # S2
            self.fire(("change", loc))

    def fire(self, key: tuple):
        """Avalia já as guardas (S6) e põe as execuções na fila (S7)."""
        for rule in self.rules.get(key, []):
            ex = Execution(self, rule)
            try:
                if rule.guard is None or ex.evaluate(rule.guard):
                    self.ready.append(ex)
            except DomoRuntimeError as e:
                self.record("error", f"erro na guarda: {e}", self.names[rule.sym])

    def run_ready(self):
        while self.ready:
            ex = self.ready.popleft()
            self._cascade += 1
            if self._cascade > MAX_CASCADE:
                self.ready.clear()
                self.record("error", f"mais de {MAX_CASCADE} execuções no mesmo instante: ciclo de regras interrompido")
                return
            try:
                delay = next(ex.steps, None)
            except DomoRuntimeError as e:
                self.record("error", f"erro: {e}", self.names[ex.rule.sym])
                continue
            if delay is not None:
                self.at(self.time + delay, RESUME, ex)

    def at(self, time: int, order: int, item):
        self._seq += 1
        heapq.heappush(self.agenda, (time, order, self._seq, item))

    def run(self, scenario: List[Happening], end: int) -> List[Entry]:
        """Simula desde as 00:00 do primeiro dia até end (inclusive) e devolve o registo."""
        for key in sorted((k for k in self.rules if k[0] in ("at", "every")), key=str):
            self.at(key[1] * 60 if key[0] == "at" else key[1], CLOCK, key)
        for h in scenario:
            self.at(h.time, OUTSIDE, h)
        while self.agenda and self.agenda[0][0] <= end:
            time, order, _, item = heapq.heappop(self.agenda)
            if time != self.time:
                self.time, self._cascade = time, 0
            if order == CLOCK:
                self.at(time + (DAY if item[0] == "at" else item[1]), CLOCK, item)
                self.fire(item)
            elif order == RESUME:
                self.ready.append(item)
            elif item.value is None:
                self.record("signal", f"signal {item.loc}")
                self.fire(("signal", item.loc))
            else:
                self.write(item.loc, item.value)
            self.run_ready()
        self.time = end
        return self.log


# ---------------------------------------------------------------- cenários

LINE = re.compile(r"(\d{1,2}):(\d{2})\s+(?:(end)|signal\s+([\w.]+)|set\s+([\w.]+)\s*=\s*(.+?))\s*$")


def parse_scenario(text: str, house: House):
    """(acontecimentos, fim em segundos) de um cenário escrito para os dispositivos de house."""
    out, day, last, end = [], 0, 0, None
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.split("//")[0].strip()
        if not line:
            continue

        def fail(why):
            raise ScenarioError(f"cenário, linha {number}: {why}")
        m = LINE.match(line)
        if not m or int(m[1]) > 23 or int(m[2]) > 59:
            fail("esperava 'HH:MM signal ref', 'HH:MM set ref = valor' ou 'HH:MM end'")
        if end is not None:
            fail("há linhas depois de 'end'")
        t = int(m[1]) * 3600 + int(m[2]) * 60
        day += t < last
        last, time = t, day * DAY + t
        if m[3]:
            end = time
            continue
        name, _, member = (m[4] or m[5]).rpartition(".")
        dev = house.devices.get(name)
        if dev is None:
            fail(f"não existe o dispositivo '{name}'")
        info = DEVICE_CATALOG[dev.type_name]
        if m[4]:
            if member not in info["events"]:
                fail(f"'{name}' não tem o evento '{member}'")
            out.append(Happening(time, Loc(dev, member)))
            continue
        if member not in info["props"]:
            fail(f"'{name}' não tem a propriedade '{member}'")
        value = parse_value(m[6], info["props"][member][0])
        if value is None:
            fail(f"valor inválido para '{member}': {m[6]}")
        try:
            check_range(dev, member, value)
        except DomoRuntimeError as e:
            fail(str(e))
        out.append(Happening(time, Loc(dev, member), value))
    return out, end if end is not None else day * DAY + last


def parse_value(text: str, type_name: str):
    if type_name == "bool":
        return {"true": True, "false": False}.get(text)
    if re.fullmatch(r"-?\d+", text):
        return coerce(int(text), type_name)
    return float(text) if type_name == "real" and re.fullmatch(r"-?\d+\.\d+", text) else None


def simulate(program: A.Program, scenario: str, **options) -> House:
    """Corre um cenário em texto; o resultado tem .log e .state."""
    house = House(program, **options)
    house.run(*parse_scenario(scenario, house))
    return house


def main(argv=None):
    import argparse
    import sys
    from pathlib import Path
    from .builder import load_file
    ap = argparse.ArgumentParser(prog="python -m domo simulate", description="Simula uma casa com uma sequência de eventos.")
    ap.add_argument("ficheiro")
    ap.add_argument("cenario")
    ap.add_argument("--inverter-empates", action="store_true",
                    help="corre pela ordem contrária as regras do mesmo evento com a mesma prioridade")
    a = ap.parse_args(argv)
    r = load_file(a.ficheiro)
    if not r.ok:
        print(r.syntax_error or "\n".join(map(str, r.errors)), file=sys.stderr)
        return 2 if r.syntax_error else 3
    try:
        house = simulate(r.program, Path(a.cenario).read_text(encoding="utf-8"), reverse_ties=a.inverter_empates)
    except ScenarioError as e:
        print(e, file=sys.stderr)
        return 1
    for entry in house.log:
        print(entry)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
