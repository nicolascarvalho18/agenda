
import os
import sys
import shlex
import json
import traceback
from pathlib import Path
from typing import Any, Dict, Tuple, Callable, List


DATA_DIR = Path.home() / ".pyagente"
TODOS_FILE = DATA_DIR / "todos.json"
ALLOWED_SHELL_CMDS = {"ls", "dir", "echo", "pwd", "cat", "type"}  

DATA_DIR.mkdir(parents=True, exist_ok=True)


def safe_eval_math(expr: str) -> Any:
    """
    Avalia expressões matemáticas simples de forma segura.
    Suporta: + - * / ** % // parênteses, números, funções math básicas.
    Não usa eval direto sem proteção.
    """
    import math, ast, operator as op

    allowed_names = {k: getattr(math, k) for k in dir(math) if not k.startswith("_")}
    allowed_names.update({"abs": abs, "round": round})


    operators = {
        ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.Div: op.truediv,
        ast.Pow: op.pow, ast.Mod: op.mod, ast.FloorDiv: op.floordiv,
        ast.USub: op.neg, ast.UAdd: op.pos
    }

    def eval_(node):
        if isinstance(node, ast.Num):
            return node.n
        if isinstance(node, ast.Constant):  # Python 3.8+
            return node.value
        if isinstance(node, ast.BinOp):
            return operators[type(node.op)](eval_(node.left), eval_(node.right))
        if isinstance(node, ast.UnaryOp):
            return operators[type(node.op)](eval_(node.operand))
        if isinstance(node, ast.Call):
            fn = eval_(node.func)
            args = [eval_(a) for a in node.args]
            return fn(*args)
        if isinstance(node, ast.Name):
            if node.id in allowed_names:
                return allowed_names[node.id]
            raise ValueError(f"Nome não permitido: {node.id}")
        if isinstance(node, ast.Expression):
            return eval_(node.body)
        raise ValueError(f"Tipo de nó não suportado: {type(node)}")

    try:
        tree = ast.parse(expr, mode="eval")
        return eval_(tree)
    except Exception as e:
        raise ValueError(f"Erro ao avaliar expressão: {e}")

def read_file(path: str) -> str:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(path)
    return p.read_text(encoding="utf-8", errors="ignore")

def write_file(path: str, content: str) -> None:
    p = Path(path)
    p.write_text(content, encoding="utf-8")
    return None

def search_files(query: str, directory: str = ".") -> List[str]:
    results = []
    base = Path(directory)
    for p in base.rglob("*"):
        if p.is_file() and query.lower() in p.name.lower():
            results.append(str(p.resolve()))
    return results

def load_todos() -> List[Dict[str, Any]]:
    if TODOS_FILE.exists():
        try:
            return json.loads(TODOS_FILE.read_text(encoding="utf-8"))
        except Exception:
            return []
    return []

def save_todos(todos: List[Dict[str, Any]]) -> None:
    TODOS_FILE.write_text(json.dumps(todos, ensure_ascii=False, indent=2), encoding="utf-8")

# ---------- Skills (ferramentas do agente) ----------
def skill_calculate(args: str) -> str:
    """Calcula expressão matemática"""
    expr = args.strip()
    if not expr:
        return "Uso: calcular <expressão>. Ex: calcular 2+2*3"
    try:
        res = safe_eval_math(expr)
        return f"Resultado: {res}"
    except Exception as e:
        return f"Erro ao calcular: {e}"

def skill_read(args: str) -> str:
    """Ler arquivo"""
    path = args.strip()
    if not path:
        return "Uso: ler <caminho_arquivo>"
    try:
        content = read_file(path)
        snippet = content[:2000]  # limita saída
        return f"Conteúdo (primeiros {len(snippet)} caracteres):\n\n{snippet}"
    except Exception as e:
        return f"Erro ao ler arquivo: {e}"

def skill_write(args: str) -> str:
    """Escrever arquivo: write <caminho> <conteúdo>"""
    parts = shlex.split(args, posix=os.name != "nt")
    if len(parts) < 2:
        return "Uso: escrever <caminho> <conteúdo (entre aspas)>"
    path = parts[0]
    content = " ".join(parts[1:])
    try:
        write_file(path, content)
        return f"Arquivo salvo em {path}"
    except Exception as e:
        return f"Erro ao salvar: {e}"

def skill_search(args: str) -> str:
    """Buscar arquivos no diretório"""
    q = args.strip()
    if not q:
        return "Uso: buscar <termo>"
    res = search_files(q)
    if not res:
        return "Nenhum arquivo encontrado."
    return "Arquivos encontrados:\n" + "\n".join(res[:50])

def skill_todo_add(args: str) -> str:
    texto = args.strip()
    if not texto:
        return "Uso: todo adicionar <texto da tarefa>"
    todos = load_todos()
    item = {"id": len(todos) + 1, "text": texto, "done": False}
    todos.append(item)
    save_todos(todos)
    return f"Tarefa adicionada: {item['id']} - {item['text']}"

def skill_todo_list(args: str) -> str:
    todos = load_todos()
    if not todos:
        return "Nenhuma tarefa."
    lines = []
    for t in todos:
        status = "✓" if t.get("done") else " "
        lines.append(f"[{status}] {t['id']}: {t['text']}")
    return "\n".join(lines)

def skill_todo_done(args: str) -> str:
    try:
        idx = int(args.strip())
    except Exception:
        return "Uso: todo feito <id>"
    todos = load_todos()
    for t in todos:
        if t["id"] == idx:
            t["done"] = True
            save_todos(todos)
            return f"Tarefa {idx} marcada como feita."
    return f"Tarefa {idx} não encontrada."

def skill_shell(args: str) -> str:
    """Executa um comando shell simples se o comando estiver na whitelist."""
    if not args.strip():
        return "Uso: shell <comando> (ex: shell ls -la)"
    tokens = shlex.split(args)
    cmd = tokens[0].lower()
    if cmd not in ALLOWED_SHELL_CMDS:
        return f"Comando '{cmd}' não permitido por segurança."
    try:
        import subprocess
        completed = subprocess.run(tokens, capture_output=True, text=True, timeout=10)
        out = completed.stdout.strip() or completed.stderr.strip()
        return f"Saída:\n{out}"
    except Exception as e:
        return f"Erro ao executar comando: {e}"

def skill_summarize(args: str) -> str:
    """Resumo muito simples: pega frases principais por heurística."""
    text = args.strip()
    if not text:
        return "Uso: resumir <texto>"
    
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    if not lines:
      
        import re
        sents = re.split(r'(?<=[.!?])\s+', text)
        summary = " ".join(sents[:3])
    else:
        summary = " ".join(lines[:3])
    if len(summary) > 800:
        summary = summary[:800] + "..."
    return f"Resumo:\n{summary}"


SKILLS: Dict[str, Callable[[str], str]] = {
    "calcular": skill_calculate,
    "calcule": skill_calculate,
    "ler": skill_read,
    "escrever": skill_write,
    "buscar": skill_search,
    "todo adicionar": skill_todo_add,
    "todo add": skill_todo_add,
    "todo listar": skill_todo_list,
    "todo list": skill_todo_list,
    "todo feito": skill_todo_done,
    "todo done": skill_todo_done,
    "shell": skill_shell,
    "resumir": skill_summarize,
    "resumo": skill_summarize
}


def plan_and_dispatch(user_input: str) -> str:
    ui = user_input.strip()
    if not ui:
        return "Diga um comando (ex: 'calcular 2+2', 'ler arquivo.txt', 'buscar relatório', 'todo adicionar comprar leite')"

 
    low = ui.lower()

  
    for key in sorted(SKILLS.keys(), key=lambda k: -len(k)):
        if low.startswith(key):
            skill = SKILLS[key]
            arg = ui[len(key):].strip()
            try:
                return skill(arg)
            except Exception as e:
                tb = traceback.format_exc()
                return f"Erro interno ao executar skill '{key}': {e}\n{tb}"

   
    if low.startswith("todo "):
       
        parts = low.split(maxsplit=2)
        if len(parts) >= 2:
            action = parts[1]
            rest = parts[2] if len(parts) == 3 else ""
            if action in ("adicionar", "add"):
                return skill_todo_add(rest)
            if action in ("listar", "list"):
                return skill_todo_list(rest)
            if action in ("feito", "done"):
                return skill_todo_done(rest)
   
    import re
    if re.fullmatch(r"[\d\s\.\+\-\*\/\%\(\)\^\,eE]+", ui.replace("**", "^")):
        
        try:
            return skill_calculate(ui)
        except Exception:
            pass

   
    tokens = ui.split(maxsplit=1)
    if tokens:
        cmd = tokens[0].lower()
        arg = tokens[1] if len(tokens) > 1 else ""
        if cmd in ("calcular", "calcule"): return skill_calculate(arg)
        if cmd in ("ler", "read"): return skill_read(arg)
        if cmd in ("escrever", "write"): return skill_write(arg)
        if cmd in ("buscar", "buscararquivo", "search"): return skill_search(arg)
        if cmd in ("shell",): return skill_shell(arg)
        if cmd in ("resumir","resumo"): return skill_summarize(arg)


    return ("Comando não reconhecido.\n"
            "Comandos disponíveis (exemplos):\n"
            " - calcular 2+2*3\n"
            " - ler notas.txt\n"
            " - escrever novo.txt \"Olá mundo\"\n"
            " - buscar relatorio\n"
            " - todo adicionar Comprar leite\n"
            " - todo listar\n"
            " - todo feito 1\n"
            " - shell ls -la\n"
            " - resumir \"texto longo aqui\"")


def print_banner():
    print("="*60)
    print("Agente Python simples — disponível como CLI")
    print("Comandos: calcular, ler, escrever, buscar, todo ..., shell, resumir")
    print("Digite 'ajuda' para ver comandos, 'sair' ou 'quit' para encerrar.")
    print("="*60)

def repl():
    print_banner()
    while True:
        try:
            user = input("\n> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nSaindo. Até mais!")
            break
        if not user:
            continue
        u = user.lower()
        if u in ("sair", "quit", "exit", "q"):
            print("Encerrando agente.")
            break
        if u in ("ajuda", "help", "?"):
            print(plan_and_dispatch("ajuda"))
            print("\nExemplos:\n  calcular 2+2\n  ler arquivo.txt\n  todo adicionar Comprar leite\n")
            continue
        if u == "debug_skills":
            print("Skills disponíveis:", ", ".join(sorted(SKILLS.keys())))
            continue
        if u == "status":
            print("Pasta de dados:", DATA_DIR)
            continue

        out = plan_and_dispatch(user)
        print(out)

# ---------- When run as script ----------
if __name__ == "__main__":
    repl()
