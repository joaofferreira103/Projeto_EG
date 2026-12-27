"""Ponto de entrada único da ferramenta: python -m domo <comando> ...

Cada comando é um módulo do pacote, que também se pode correr sozinho.
"""
import subprocess
import sys
from importlib import import_module

# comando -> (módulo, descrição, exemplo de argumentos)
COMMANDS = {
    "check": ("analisador", "verifica o programa: léxico, sintaxe e semântica", "casa.domo [--tokens|--tree|--stats]"),
    "ast": ("builder", "mostra o AST com tipos e nomes resolvidos", "casa.domo"),
    "format": ("pretty", "volta a escrever o programa com a formatação normal", "casa.domo"),
    "cfg": ("cfg", "grafo de fluxo de controlo de regras e cenas", "casa.domo [--unidade R] [--defuse] [--formato svg -o f.svg]"),
    "graph": ("interaction", "grafo de interação entre regras", "casa.domo [--formato svg -o f.svg]"),
    "analyze": ("analyses", "avisos sobre a configuração da casa", "casa.domo"),
    "transform": ("transform", "simplifica o programa sem mudar o que ele faz", "casa.domo [--diff] [-o nova.domo]"),
    "simulate": ("interp", "simula a casa com um cenário de acontecimentos", "casa.domo cenario.txt"),
    "report": ("report", "página HTML com tudo: avisos, grafos, antes e depois, simulação", "casa.domo [--cenario c.txt] [-o r.html]"),
}


def usage() -> str:
    out = ["Uso: python -m domo <comando> <ficheiro.domo> [opções]", ""]
    for name, (_, text, args) in COMMANDS.items():
        out.append(f"  {name:<10} {text}\n{'':<13}{args}")
    out += ["", "python -m domo <comando> --help mostra as opções de cada um.",
            "Código de saída: 0 = OK, 1 = erro léxico ou de ficheiro, 2 = erro sintático, 3 = erro semântico."]
    return "\n".join(out)


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] in ("-h", "--help"):
        print(usage())
        return 0 if argv else 1
    name, *rest = argv
    if name not in COMMANDS:
        print(f"comando desconhecido: '{name}'\n\n{usage()}", file=sys.stderr)
        return 1
    try:
        return import_module(f"domo.{COMMANDS[name][0]}").main(rest)
    except FileNotFoundError as e:
        print(f"o ficheiro '{e.filename}' não existe", file=sys.stderr)
    except OSError as e:
        print(f"não foi possível abrir '{e.filename}': {e.strerror}", file=sys.stderr)
    except UnicodeDecodeError:
        print("o ficheiro não é texto em UTF-8", file=sys.stderr)
    except subprocess.CalledProcessError as e:
        print(f"o Graphviz falhou: {e.stderr}", file=sys.stderr)
    except RuntimeError as e:               # falta o Graphviz
        print(e, file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
