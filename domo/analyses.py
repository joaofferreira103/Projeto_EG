"""Análises estáticas: avisos sobre programas válidos que configuram mal a casa.

Os avisos não são erros: o programa corre na mesma. O catálogo está em docs/AVISOS.md.

Dentro de uma regra ou cena (CFG e fluxo de dados):
    deadBranch       bloco que nunca executa
    deadStore        valor de uma variável local que nunca é lido
    unusedVariable   variável local que nunca é lida
Entre regras (grafo de interação):
    deadRule         regra cuja guarda é sempre falsa
    ruleConflict     regras do mesmo evento, com a mesma prioridade, que deixam valores diferentes
    triggerCycle     regras que se disparam umas às outras em ciclo
    stateOverride    regra de sensor ou periódica que desfaz o que outra fez a uma hora marcada

O código que a propagação de constantes mostra que nunca corre não gera outros avisos.

Uso: python -m domo.analyses ficheiro.domo
Código de saída: 0 (com ou sem avisos), 2 = erro léxico ou sintático, 3 = erro semântico.
"""
from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple

from . import ast as A
from .cfg import CFG, build_cfgs
from .constants import UNKNOWN, Constants
from .dataflow import Analysis, ReachingDefinitions, solve
from .interaction import Effect, InteractionGraph, build_interaction
from .locations import Loc
from .pretty import expr as expr_text

NEGATED = {"==": "!=", "!=": "==", "<": ">=", ">=": "<", ">": "<=", "<=": ">"}


@dataclass(frozen=True)
class Warning:
    code: str
    line: int
    col: int
    unit: str               # regra ou cena
    message: str

    def __str__(self):
        return f"linha {self.line}, coluna {self.col}: [{self.code}] {self.message}"


class LiveLocals(Analysis[frozenset]):
    """Variáveis locais cujo valor ainda pode ser lido (backward)."""
    forward = False

    def boundary(self, cfg):
        return frozenset()

    def bottom(self, cfg):
        return frozenset()

    def join(self, facts):
        return frozenset().union(*facts)

    def transfer(self, node, fact):
        return (fact - node.kills) | {l for l in node.uses if l.is_local}


class Analyzer:
    def __init__(self, program: A.Program):
        self.cfgs = build_cfgs(program)
        self.ig: InteractionGraph = build_interaction(program, self.cfgs)
        self.constants = Constants(program, self.cfgs)
        self.warnings: List[Warning] = []

    def run(self) -> List[Warning]:
        for cfg in self.cfgs.units.values():
            self.dead_rule(cfg)
            self.dead_branches(cfg)
            self.dead_stores(cfg)
        self.rule_conflicts()
        self.trigger_cycles()
        self.state_overrides()
        return sorted(self.warnings, key=lambda w: (w.line, w.col, w.code, w.message))

    def warn(self, code: str, node: A.Node, unit: str, message: str):
        self.warnings.append(Warning(code, node.line, node.col, unit, message))

    # ------------------------------------------------------------ auxiliares

    def runs(self, unit: str, node: int) -> bool:
        """O nó pode executar?"""
        return self.constants.values(unit)[node] is not None

    def is_dead(self, rule: str) -> bool:
        cfg = self.cfgs.units[rule]
        return any(n.kind == "guard" and self.constants.condition(n, {}) is False for n in cfg.nodes.values())

    def live_rules(self) -> List[str]:
        return [r for r in self.ig.rules if not self.is_dead(r)]

    def value(self, e: Effect):
        """Valor constante de uma escrita, ou UNKNOWN."""
        env = self.constants.values(e.unit)[e.node]
        return self.constants.written_value(self.cfgs.units[e.unit].nodes[e.node], e.loc, env)

    def effects(self, unit: str, _seen: Optional[Set[str]] = None) -> List[Effect]:
        """Escritas que podem mesmo acontecer, incluindo as das cenas ativadas."""
        seen = _seen if _seen is not None else set()
        if unit in seen:
            return []
        seen.add(unit)
        out = [e for e in self.ig.effects[unit] if self.runs(unit, e.node)]
        for n in self.cfgs.units[unit].nodes.values():
            if n.kind == "call" and self.runs(unit, n.id):
                out += self.effects(self.cfgs.by_symbol[n.callee].name, seen)
        return out

    def final_effects(self, unit: str) -> Dict[Loc, List[Effect]]:
        """As escritas que podem dar o valor de cada localização quando a unidade acaba."""
        cfg = self.cfgs.units[unit]
        direct = {(e.node, e.loc): e for e in self.ig.effects[unit]}
        out: Dict[Loc, List[Effect]] = {}
        for node, loc in solve(cfg, ReachingDefinitions())[0][cfg.exit]:
            if node == cfg.entry or loc.is_local or not self.runs(unit, node):
                continue
            n = cfg.nodes[node]
            out.setdefault(loc, []).extend(
                self.final_effects(self.cfgs.by_symbol[n.callee].name).get(loc, []) if n.kind == "call"
                else [direct[node, loc]])
        return out

    def differ(self, a: List[Effect], b: List[Effect]) -> bool:
        """As escritas de a e de b podem deixar valores diferentes?"""
        values = [self.value(e) for e in a + b]
        return any(v is UNKNOWN or v != values[0] for v in values)

    def short(self, unit: str) -> str:
        return unit.split(".")[-1]

    @staticmethod
    def how(effects: List[Effect]) -> str:
        return " ou ".join(sorted({e.how for e in effects}))

    # ------------------------------------------------------------ dentro de uma regra

    def dead_rule(self, cfg: CFG):
        if cfg.kind != "rule" or not self.is_dead(cfg.name):
            return
        guard = cfg.decl.guard
        never = sorted({r.symbol.qualname for r in A.walk(guard)
                        if isinstance(r, A.Ref) and r.kind == "var" and r.symbol in self.constants.fixed})
        why = f" ({', '.join(never)}: nenhuma regra ou cena muda o valor inicial)" if never else ""
        self.warn("deadRule", guard, cfg.name,
                  f"A regra '{cfg.decl.name}' nunca faz nada: a guarda '{expr_text(guard)}' é sempre falsa{why}.")

    def dead_branches(self, cfg: CFG):
        for n in cfg.nodes.values():
            env = self.constants.values(cfg.name)[n.id]
            if env is None or n.kind not in ("branch", "loop_test"):
                continue
            cond = self.constants.condition(n, env)
            if n.kind == "loop_test" and cond is False:
                self.warn("deadBranch", n.ast, cfg.name,
                          f"O corpo de 'repeat {expr_text(n.ast.count)} times' nunca executa: são zero ou menos voltas.")
            elif n.kind == "branch" and cond is False:
                self.warn("deadBranch", n.ast, cfg.name,
                          f"O bloco deste if nunca executa: '{expr_text(n.ast.cond)}' é sempre falso.")
            elif n.kind == "branch" and cond is True and n.ast.orelse is not None:
                self.warn("deadBranch", n.ast, cfg.name,
                          f"O else deste if nunca executa: '{expr_text(n.ast.cond)}' é sempre verdadeiro.")

    def dead_stores(self, cfg: CFG):
        read = local_reads(cfg.decl)
        live = solve(cfg, LiveLocals())[1]
        for n in cfg.nodes.values():
            if not self.runs(cfg.name, n.id):
                continue
            for loc in n.defs:
                if not loc.is_local or n.kind == "call":
                    continue
                name = loc.symbol.name
                if loc.symbol not in read:
                    if n.kind == "decl":
                        self.warn("unusedVariable", n.ast, cfg.name, f"'{name}' nunca é lida.")
                elif n.kind == "decl" and (n.ast.const or len(redefinitions(cfg, n.id, loc)) > 1):
                    continue        # o Domo exige inicializador: aqui o utilizador não o pode evitar
                elif loc not in live[n.id]:
                    self.warn("deadStore", n.ast, cfg.name,
                              f"O valor dado aqui a '{name}' nunca é lido: é substituído ou a execução acaba antes.")

    # ------------------------------------------------------------ entre regras

    def rule_conflicts(self):
        rules = self.live_rules()
        final = {r: self.final_effects(r) for r in rules}
        for i, r1 in enumerate(rules):
            for r2 in rules[i + 1:]:
                t1, t2 = self.ig.triggers[r1], self.ig.triggers[r2]
                d1, d2 = self.cfgs.units[r1].decl, self.cfgs.units[r2].decl
                if (t1.kind, t1.key) != (t2.kind, t2.key) or (d1.priority or 0) != (d2.priority or 0) \
                        or exclusive(d1.guard, d2.guard):
                    continue
                for loc in sorted(final[r1].keys() & final[r2].keys(), key=str):
                    a, b = final[r1][loc], final[r2][loc]
                    if self.differ(a, b) and not all(map(accumulates, a + b)):
                        self.warn("ruleConflict", d2, r2,
                                  f"'{d1.name}' (linha {d1.line}) e '{d2.name}' reagem a '{t1}' com a mesma prioridade "
                                  f"e escrevem {loc}: {self.how(a)} contra {self.how(b)}. O resultado depende da ordem; "
                                  f"use priority para escolher qual fica.")

    def trigger_cycles(self):
        rules = self.live_rules()
        # regra -> {regra que pode disparar: propriedades por onde o faz}
        edges: Dict[str, Dict[str, Set[Loc]]] = {r: {} for r in rules}
        for r in rules:
            for e in self.effects(r):
                for r2 in self.ig.rules_triggered_by(e.loc):
                    if r2 in edges:
                        edges[r].setdefault(r2, set()).add(e.loc)
        done: Set[str] = set()
        for r in rules:
            path = shortest_cycle(edges, r)
            if r in done or not path:
                continue
            component = {x for x in reachable(edges, r) if r in reachable(edges, x)}
            done |= component
            props = {l for x in component for y, locs in edges[x].items() if y in component for l in locs}
            writes = {l: [e for x in sorted(component) for e in self.effects(x) if e.loc == l] for l in props}
            text = "".join([self.short(path[0])] + [
                f" → {' / '.join(sorted(map(str, edges[a][b])))} → {self.short(b)}" for a, b in zip(path, path[1:])])
            if any(self.differ(es, []) for es in writes.values()):
                end = "Podem disparar-se sem parar."
            else:
                end = "Param ao fim de uma volta, porque escrevem sempre o mesmo valor, mas anulam qualquer outro ajuste."
            self.warn("triggerCycle", self.cfgs.units[r].decl, r, f"Ciclo de regras: {text}. {end}")

    def state_overrides(self):
        """Uma regra a uma hora marcada fixa um estado; outra, que dispara muitas vezes, muda-o."""
        rules = self.live_rules()
        final = {r: self.final_effects(r) for r in rules}
        for r1 in (r for r in rules if self.ig.triggers[r].kind == "at"):
            for r2 in (r for r in rules if self.ig.triggers[r].kind != "at"):
                locs = [l for l in sorted(final[r1].keys() & final[r2].keys(), key=str)
                        if l.is_property and self.differ(final[r1][l], final[r2][l])]
                if locs:
                    d1, d2 = self.cfgs.units[r1].decl, self.cfgs.units[r2].decl
                    self.warn("stateOverride", d2, r2,
                              f"'{d2.name}' ({self.ig.triggers[r2]}) pode desfazer o que '{d1.name}' "
                              f"({self.ig.triggers[r1]}, linha {d1.line}) faz em {', '.join(map(str, locs))}.")


# ---------------------------------------------------------------- funções auxiliares

def local_reads(decl) -> set:
    """Símbolos lidos no corpo de uma regra ou cena (o alvo de uma atribuição não é uma leitura)."""
    targets = {id(n.target) for n in A.walk(decl) if isinstance(n, A.Assign)}
    return {n.symbol for n in A.walk(decl) if isinstance(n, A.Ref) and id(n) not in targets}


def redefinitions(cfg: CFG, start: int, loc: Loc) -> Set[int]:
    """As primeiras escritas em loc que se podem seguir a start."""
    seen, found, todo = set(), set(), [d for d, _ in cfg.succ(start)]
    while todo:
        n = todo.pop()
        if n in seen:
            continue
        seen.add(n)
        if loc in cfg.nodes[n].defs:
            found.add(n)
        else:
            todo += [d for d, _ in cfg.succ(n)]
    return found


def key(e: A.Expr):
    """Identifica uma expressão pelo que designa: o mesmo nome em zonas diferentes é diferente."""
    if isinstance(e, A.Ref):
        return ("ref", e.symbol, e.member)
    if isinstance(e, A.Unary):
        return (e.op, key(e.operand))
    if isinstance(e, A.Binary):
        return (e.op, key(e.left), key(e.right))
    if isinstance(e, A.TimeLit):
        return ("time", e.minutes)
    return (type(e).__name__, getattr(e, "value", None))


def conjuncts(e: Optional[A.Expr]) -> List[A.Expr]:
    if isinstance(e, A.Binary) and e.op == "and":
        return conjuncts(e.left) + conjuncts(e.right)
    return [e] if e is not None else []


def negation(e: A.Expr):
    """key() da negação de e."""
    if isinstance(e, A.Unary) and e.op == "not":
        return key(e.operand)
    if isinstance(e, A.Binary) and e.op in NEGATED:
        return (NEGATED[e.op], key(e.left), key(e.right))
    return ("not", key(e))


def exclusive(g1: Optional[A.Expr], g2: Optional[A.Expr]) -> bool:
    """As guardas nunca são verdadeiras ao mesmo tempo? Só reconhece uma condição e a sua
    negação ('away' e 'not away', 'x > 5' e 'x <= 5'). As guardas avaliam-se no mesmo instante (S6)."""
    ks = {key(c) for c in conjuncts(g1)}
    return any(negation(c) in ks for c in conjuncts(g2)) or \
        any(negation(c) in {key(d) for d in conjuncts(g2)} for c in conjuncts(g1))


def accumulates(e: Effect) -> bool:
    """x = x + k ou x = x - k: a ordem entre várias destas não muda o resultado."""
    s = e.stmt
    if not isinstance(s, A.Assign) or not isinstance(s.value, A.Binary) or s.value.op not in ("+", "-"):
        return False
    me = key(s.target)
    return key(s.value.left) == me and not any(
        not isinstance(n, (A.IntLit, A.RealLit)) for n in A.walk(s.value.right))


def reachable(edges, start) -> Set[str]:
    """Regras a que se chega a partir de start com pelo menos um passo."""
    seen, todo = set(), list(edges[start])
    while todo:
        r = todo.pop()
        if r not in seen:
            seen.add(r)
            todo += edges[r]
    return seen


def shortest_cycle(edges, start) -> Optional[Tuple[str, ...]]:
    seen, todo = set(), [(start,)]
    while todo:
        path = todo.pop(0)
        for r in edges[path[-1]]:
            if r == start:
                return path + (start,)
            if r not in seen:
                seen.add(r)
                todo.append(path + (r,))
    return None


def analyze(program: A.Program) -> List[Warning]:
    """Avisos de um programa sem erros semânticos, por ordem de linha."""
    return Analyzer(program).run()


def main(argv=None):
    import argparse
    import sys
    from .builder import load_file
    ap = argparse.ArgumentParser(prog="python -m domo analyze", description="Avisos sobre a configuração da casa.")
    ap.add_argument("ficheiro")
    a = ap.parse_args(argv)
    r = load_file(a.ficheiro)
    if not r.ok:
        print(r.syntax_error or "\n".join(map(str, r.errors)), file=sys.stderr)
        return 2 if r.syntax_error else 3
    warnings = analyze(r.program)
    for w in warnings:
        print(w)
    print(f"{len(warnings)} aviso(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
