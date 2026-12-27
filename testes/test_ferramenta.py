"""Fase 4: comando único e página HTML."""
import contextlib
import io
import tempfile
from html.parser import HTMLParser
from pathlib import Path

from domo import render, report
from domo.__main__ import COMMANDS, main

from .comum import EXEMPLOS, Relatorio, exemplo

FULL = str(EXEMPLOS / "valid" / "03_full.domo")
DIA = str(EXEMPLOS / "cenarios" / "dia_03_full.txt")
SEMANTICO = str(EXEMPLOS / "invalid_semantic" / "03_readOnly_power.domo")
VAZIAS = {"meta", "br"}


def corre(*args):
    """(código de saída, stdout, stderr) de python -m domo args."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            codigo = main(list(args))
        except SystemExit as e:             # --help
            codigo = e.code
    return codigo, out.getvalue(), err.getvalue()


class Pagina(HTMLParser):
    """Confirma que as etiquetas fecham, junta o texto e regista recursos externos."""

    def __init__(self, html):
        super().__init__()
        self.abertas, self.erros, self.texto, self.ids, self.externos = [], [], [], [], []
        self.feed(html)
        self.erros += self.abertas

    def handle_starttag(self, tag, attrs):
        if tag not in VAZIAS:
            self.abertas.append(tag)
        a = dict(attrs)
        self.ids.append(a.get("id"))
        self.externos += [v for k, v in attrs if k in ("src", "href") and v and not v.startswith("#")]

    def handle_startendtag(self, tag, attrs):
        pass

    def handle_endtag(self, tag):
        if not self.abertas or self.abertas.pop() != tag:
            self.erros.append(tag)

    def handle_data(self, data):
        self.texto.append(data)


def correr(r: Relatorio):
    r.secao("Ferramenta")
    with tempfile.TemporaryDirectory() as pasta:
        extra = {"simulate": [DIA], "report": ["--cenario", DIA, "-o", str(Path(pasta) / "r.html")]}
        for nome in COMMANDS:
            codigo, out, err = corre(nome, FULL, *extra.get(nome, []))
            r.verifica(codigo == 0 and bool(out or nome == "report"), f"domo {nome}", err)
            codigo, out, _ = corre(nome, "--help")
            r.verifica(codigo == 0 and f"domo {nome}" in out, f"domo {nome} --help")
        html = (Path(pasta) / "r.html").read_text(encoding="utf-8")

        com_erro = {n: corre(n, SEMANTICO, *([DIA] if n == "simulate" else ["-o", str(Path(pasta) / "e.html")] if n == "report" else []))[0]
                    for n in COMMANDS if n != "format"}
        r.verifica(set(com_erro.values()) == {3}, "um erro semântico dá sempre o código 3", com_erro)
        r.verifica("readOnly" in (Path(pasta) / "e.html").read_text(encoding="utf-8"), "a página de um programa com erros mostra-os")

    codigo, _, err = corre("analyze", "nao_existe.domo")
    r.verifica(codigo == 1 and "não existe" in err, "ficheiro que não existe", err)
    codigo, _, err = corre("nada")
    r.verifica(codigo == 1 and "desconhecido" in err, "comando que não existe", err)

    p = Pagina(html)
    texto = "".join(p.texto)
    r.verifica(not p.erros, "a página é HTML bem formado", p.erros[:5])
    r.verifica(not p.externos, "a página não usa recursos externos", p.externos[:3])
    r.verifica({"avisos", "codigo", "interacao", "cfg", "simplificado", "simulacao"} <= set(p.ids), "a página tem todas as partes")
    r.verifica(texto.count("stateOverride") == 3 and "deadRule" in texto, "a página mostra os 4 avisos de 03_full")
    r.verifica("fazem exatamente o mesmo" in texto, "a página compara o original e o simplificado")
    perigoso, _ = report.build_report('home "<script>x</script>" { }', "a&b.domo")
    r.verifica("<script>x" not in perigoso and "a&amp;b" in perigoso, "o texto do programa é escapado")

    which = render.shutil.which
    try:
        render.shutil.which = lambda _: None
        codigo, _, err = corre("graph", FULL, "--formato", "svg")
        r.verifica(codigo == 1 and "Graphviz" in err, "sem Graphviz: mensagem clara", err)
        sem, codigo = report.build_report(exemplo("valid/03_full.domo"), "x")
        r.verifica(codigo == 0 and "<svg" not in sem and "Regras e eventos" in sem, "sem Graphviz: a página mostra os grafos em texto")
    finally:
        render.shutil.which = which
