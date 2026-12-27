"""Все русские тексты программы проходят через tr() и имеют перевод с теми же подстановками."""
import ast, re, sys
from pathlib import Path
from _env import check, done
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT)); sys.stdout.reconfigure(encoding="utf-8")
from src.common.lang_en import TEXTS
RU = re.compile("[а-яё]", re.I); used, bare = set(), []
for f in ROOT.glob("src/**/*.py"):
    if f.name in ("lang_en.py", "web_page.py"): continue
    tree = ast.parse(f.read_text("utf-8")); skip = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant): skip.add(n.value)
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div): skip.add(n.right)  # имя папки в пути
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "tr":
            for a in ast.walk(n.args[0]):
                if isinstance(a, ast.Constant): skip.add(a); isinstance(a.value, str) and RU.search(a.value) and used.add(a.value)
    bare += ["%s:%d %s" % (f.name, n.lineno, n.value[:40]) for n in ast.walk(tree)
             if isinstance(n, ast.Constant) and isinstance(n.value, str) and RU.search(n.value) and n not in skip]
marks = lambda t: (sorted(re.findall(r"\{\d[^}]*\}", t)), re.findall(r"%[sdr]", t))
check("нет текстов мимо tr()", not bare, bare)
check("у каждого текста есть перевод", used <= set(TEXTS), used - set(TEXTS))
check("нет лишних переводов", set(TEXTS) <= used, set(TEXTS) - used)
check("подстановки совпадают", all(marks(a) == marks(b) for a, b in TEXTS.items()), [a for a, b in TEXTS.items() if marks(a) != marks(b)])
check("в переводе нет русских букв", not [b for b in TEXTS.values() if RU.search(b)])
done()
