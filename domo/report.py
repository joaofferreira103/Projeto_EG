"""Página HTML com o resultado de todas as fases sobre um programa.

Um só ficheiro, sem recursos externos: abre-se em qualquer browser, mesmo sem rede.
Mostra o código com os avisos (ou os erros) junto às linhas, o grafo de interação, o CFG
de cada regra e cena, o programa simplificado e, com --cenario, a simulação antes e depois.
Os grafos precisam do Graphviz; sem ele aparecem em texto.

Uso: python -m domo.report ficheiro.domo [--cenario cenario.txt] [-o relatorio.html]
"""
import re
import shutil
from html import escape
from pathlib import Path
from typing import Dict, List, Optional

from .analyses import Warning, analyze
from .builder import load
from .cfg import build_cfgs, to_graph, to_text
from .constants import Constants
from .interaction import build_interaction
from .interp import House, parse_scenario
from .pretty import pretty
from .render import to_svg
from .transform import simplify

WARN, DEAD = "#ffd9b3", "#d9d9d9"

CSS = """
body { font: 16px/1.5 system-ui, sans-serif; color: #1c1c1c; background: #fff; max-width: 1100px; margin: 0 auto; padding: 24px; }
h1 { font-size: 28px; margin: 0; } h2 { font-size: 21px; margin: 40px 0 8px; } p { margin: 6px 0 12px; }
code, pre, .code, .log { font: 14px/1.55 ui-monospace, Menlo, Consolas, monospace; }
.code { border: 1px solid #ccc; border-radius: 6px; overflow-x: auto; padding: 8px 0; }
.line { white-space: pre; padding: 0 12px; min-width: max-content; } .line i { display: inline-block; width: 36px; color: #6b6b6b; font-style: normal; user-select: none; }
.marked { background: #fff0e0; } .note { font: 15px/1.45 system-ui, sans-serif; background: #fff0e0; border-left: 4px solid #c25700; margin: 0 0 4px 48px; padding: 4px 12px; max-width: 900px; }
.error { background: #fde4e4; border-color: #b00020; } .note b { font-weight: 600; }
.graph { border: 1px solid #ccc; border-radius: 6px; overflow: auto; padding: 8px; } .graph svg { display: block; margin: auto; max-width: 100%; height: auto; }
.columns { display: grid; grid-template-columns: repeat(auto-fit, minmax(420px, 1fr)); gap: 16px; } .columns h3 { font-size: 16px; margin: 0 0 6px; }
.gone { background: #fde4e4; } .new { background: #dff3e3; }
select { font: inherit; padding: 4px 8px; margin-bottom: 8px; } nav a { margin-right: 16px; } a { color: #0b57a4; }
table { border-collapse: collapse; width: 100%; } td, th { text-align: left; padding: 2px 12px 2px 0; border-bottom: 1px solid #e5e5e5; vertical-align: top; }
.outside td { color: #5c5c5c; } .notify td { font-weight: 600; } .fail td { color: #b00020; }
.ok { background: #dff3e3; padding: 8px 12px; border-radius: 6px; } .bad { background: #fde4e4; padding: 8px 12px; border-radius: 6px; }
"""

JS = """
const choice = document.getElementById('unit');
function show() { document.querySelectorAll('.unit').forEach(u => u.hidden = u.id !== choice.value); }
if (choice) { choice.onchange = show; show(); }
"""


def svg(graph, text: str) -> str:
    if not shutil.which("dot"):
        return f"<pre>{escape(text)}</pre><p>Instale o Graphviz para ver o grafo desenhado.</p>"
    return re.sub(r"^.*?(?=<svg)", "", to_svg(graph), flags=re.S)


def listing(src: str, notes: Dict[int, List[str]], css: str = "") -> str:
    """Código com números de linha; notes: linha -> HTML a pôr por baixo."""
    out = []
    for i, line in enumerate(src.splitlines(), 1):
        out.append(f'<div class="line{" marked" if i in notes else ""}" id="l{i}"><i>{i}</i>{escape(line)}</div>')
        out += [f'<div class="note {css}">{n}</div>' for n in notes.get(i, [])]
    return f'<div class="code">{"".join(out)}</div>'


def warnings_section(src: str, warnings: List[Warning]) -> str:
    notes: Dict[int, List[str]] = {}
    for w in warnings:
        notes.setdefault(w.line, []).append(f"<b>{w.code}</b> {escape(w.message)}")
    n = len(warnings)
    intro = "Nenhum aviso." if not n else f"{n} aviso{'s' if n > 1 else ''}:"
    items = "".join(f'<li><a href="#l{w.line}">Linha {w.line}</a>: {escape(w.message)}</li>' for w in warnings)
    return f'<h2 id="avisos">Avisos</h2><p>{intro}</p><ul>{items}</ul><h2 id="codigo">Código</h2>{listing(src, notes)}'


def graphs_section(program, warnings: List[Warning]) -> str:
    pcfg = build_cfgs(program)
    ig = build_interaction(program, pcfg)
    constants = Constants(program, pcfg)
    flagged = {w.unit for w in warnings}
    g = ig.to_graph()
    g.title, g.direction = "", "LR"
    for n in g.nodes:
        if n.label in flagged:
            n.fill = WARN
    out = ['<h2 id="interacao">Que regras mexem no quê</h2>',
           '<p>Eventos, regras (contorno grosso), cenas e o que cada uma escreve. A laranja, as regras com avisos.</p>',
           f'<div class="graph">{svg(g, ig.to_text())}</div>',
           '<h2 id="cfg">Dentro de cada regra e cena</h2>',
           '<p>Ordem das instruções e, a tracejado, de onde vem cada valor lido. A cinzento, o que nunca corre.</p>',
           '<select id="unit" aria-label="Regra ou cena">']
    out += [f'<option value="u{i}">{escape(name)}{" (com avisos)" if name in flagged else ""}</option>'
            for i, name in enumerate(pcfg.units)]
    out.append("</select>")
    for i, (name, cfg) in enumerate(pcfg.units.items()):
        g, values = to_graph(cfg, defuse=True), constants.values(name)
        g.title = ""
        for node, n in zip(cfg.nodes.values(), g.nodes):
            if values[node.id] is None and node.kind != "exit":
                n.fill = DEAD
        out.append(f'<div class="graph unit" id="u{i}">{svg(g, to_text(cfg))}</div>')
    return "".join(out)


def transform_section(before, after) -> str:
    from difflib import SequenceMatcher
    a, b = pretty(before).splitlines(), pretty(after).splitlines()
    gone, new = set(), set()
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag != "equal":
            gone.update(range(i1, i2))
            new.update(range(j1, j2))

    def side(title, lines, marked, css):
        body = "".join(f'<div class="line {css if i in marked else ""}"><i>{i + 1}</i>{escape(l)}</div>'
                       for i, l in enumerate(lines))
        return f'<div><h3>{title}</h3><div class="code">{body}</div></div>'
    intro = f"De {len(a)} para {len(b)} linhas, com o mesmo comportamento." if a != b else "Não há nada a simplificar."
    return (f'<h2 id="simplificado">Programa simplificado</h2><p>{intro}</p><div class="columns">'
            + side("Antes", a, gone, "gone") + side("Depois", b, new, "new") + "</div>")


def simulation_section(before, after, scenario: str) -> str:
    logs = []
    for p in (before, after):
        house = House(p)
        logs.append(house.run(*parse_scenario(scenario, house)))
    same = logs[0] == logs[1]
    verdict = ('<p class="ok">O programa original e o simplificado fazem exatamente o mesmo neste cenário.</p>' if same
               else '<p class="bad">O programa original e o simplificado fazem coisas diferentes neste cenário.</p>')
    rows = []
    for e in logs[0]:
        clock, _, _ = str(e).partition("  ")
        css = {"notify": "notify", "error": "fail"}.get(e.kind, "" if e.unit else "outside")
        rows.append(f'<tr class="{css}"><td>{clock}</td><td>{escape(e.unit or "(exterior)")}</td><td>{escape(e.text)}</td></tr>')
    return ('<h2 id="simulacao">Simulação</h2>' + verdict + '<div class="log" style="overflow-x:auto"><table>'
            '<tr><th>Hora</th><th>Quem</th><th>O que aconteceu</th></tr>' + "".join(rows) + "</table></div>")


def page(title: str, body: str, links=()) -> str:
    nav = "".join(f'<a href="#{i}">{t}</a>' for i, t in links)
    return (f'<!DOCTYPE html>\n<html lang="pt">\n<head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            f"<title>{escape(title)}</title><style>{CSS}</style></head>\n<body><h1>{escape(title)}</h1><nav>{nav}</nav>"
            f"{body}<script>{JS}</script></body>\n</html>\n")


def build_report(src: str, name: str, scenario: Optional[str] = None):
    """(página, código de saída). Com erros, a página mostra só o código e os erros."""
    r = load(src)
    if r.syntax_error:
        return page(name, f'<h2>Erro de sintaxe</h2><pre class="bad">{escape(r.syntax_error)}</pre>{listing(src, {})}'), 2
    if r.errors:
        notes: Dict[int, List[str]] = {}
        for e in r.errors:
            notes.setdefault(e.line, []).append(f"<b>{e.code}</b> {escape(e.msg)}")
        return page(name, f"<h2>{len(r.errors)} erro(s) semântico(s)</h2>{listing(src, notes, 'error')}"), 3
    warnings, after = analyze(r.program), simplify(r.program)
    links = [("avisos", "Avisos"), ("codigo", "Código"), ("interacao", "Interação"), ("cfg", "Fluxo"), ("simplificado", "Simplificado")]
    body = warnings_section(src, warnings) + graphs_section(r.program, warnings) + transform_section(r.program, after)
    if scenario is not None:
        links.append(("simulacao", "Simulação"))
        body += simulation_section(r.program, after, scenario)
    return page(f"{r.program.name} ({name})", body, links), 0


def main(argv=None):
    import argparse
    import sys
    from .interp import ScenarioError
    ap = argparse.ArgumentParser(prog="python -m domo report", description="Página HTML com avisos, grafos, simplificação e simulação.")
    ap.add_argument("ficheiro")
    ap.add_argument("--cenario", help="cenário a simular antes e depois de simplificar")
    ap.add_argument("-o", "--saida", default="relatorio.html")
    a = ap.parse_args(argv)
    src = Path(a.ficheiro).read_text(encoding="utf-8")
    scenario = Path(a.cenario).read_text(encoding="utf-8") if a.cenario else None
    try:
        html, code = build_report(src, Path(a.ficheiro).name, scenario)
    except ScenarioError as e:
        print(e, file=sys.stderr)
        return 1
    Path(a.saida).write_text(html, encoding="utf-8")
    print(f"escrito {a.saida}" + ("" if code == 0 else " (o programa tem erros)"), file=sys.stderr)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
