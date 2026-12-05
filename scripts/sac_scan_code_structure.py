#!/usr/bin/env python3
"""Lightweight reverse-engineering of modules, classes, methods, and functions.

Stack-agnostic heuristics — not a full language server. Captures enough structure
for the architecture second brain (ownership, blast radius, design-time packs).
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sac_common import slugify  # noqa: E402

SKIP_DIRS = {
    ".git", "node_modules", "vendor", "dist", "build", ".venv", "venv",
    "__pycache__", ".tox", "coverage", ".next", "target", "out",
    "generated", ".turbo", ".cache",
}

# language by extension
LANG = {
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".go": "go",
    ".java": "java",
    ".kt": "kotlin",
    ".cs": "csharp",
    ".rb": "ruby",
    ".rs": "rust",
    ".php": "php",
    ".scala": "scala",
}

# class / function patterns (best-effort)
CLASS_RX = {
    "python": re.compile(r"^class\s+(\w+)", re.M),
    "typescript": re.compile(r"^(?:export\s+)?(?:abstract\s+)?class\s+(\w+)", re.M),
    "javascript": re.compile(r"^(?:export\s+)?class\s+(\w+)", re.M),
    "go": re.compile(r"^type\s+(\w+)\s+struct\b", re.M),
    "java": re.compile(r"(?:public|protected|private)?\s*(?:static\s+)?(?:final\s+)?class\s+(\w+)", re.M),
    "kotlin": re.compile(r"^(?:data\s+)?class\s+(\w+)", re.M),
    "csharp": re.compile(r"(?:public|internal|private)?\s*(?:static\s+)?(?:partial\s+)?class\s+(\w+)", re.M),
    "ruby": re.compile(r"^class\s+(\w+)", re.M),
    "rust": re.compile(r"^(?:pub\s+)?struct\s+(\w+)", re.M),
    "php": re.compile(r"class\s+(\w+)", re.M),
    "scala": re.compile(r"^(?:case\s+)?class\s+(\w+)", re.M),
}

FUNC_RX = {
    "python": re.compile(r"^def\s+(\w+)\s*\(", re.M),
    "typescript": re.compile(
        r"^(?:export\s+)?(?:async\s+)?function\s+(\w+)\s*\(|^(?:export\s+)?const\s+(\w+)\s*=\s*(?:async\s*)?\(",
        re.M,
    ),
    "javascript": re.compile(
        r"^(?:export\s+)?(?:async\s+)?function\s+(\w+)\s*\(|^(?:export\s+)?const\s+(\w+)\s*=\s*(?:async\s*)?\(",
        re.M,
    ),
    "go": re.compile(r"^func\s+(?:\([^)]+\)\s+)?(\w+)\s*\(", re.M),
    "java": re.compile(
        r"(?:public|protected|private)\s+(?:static\s+)?[\w<>,\[\]\s]+\s+(\w+)\s*\(",
        re.M,
    ),
    "kotlin": re.compile(r"^\s*fun\s+(\w+)\s*\(", re.M),
    "csharp": re.compile(
        r"(?:public|private|protected|internal)\s+(?:static\s+)?[\w<>,\[\]\?]+\s+(\w+)\s*\(",
        re.M,
    ),
    "ruby": re.compile(r"^\s*def\s+(\w+)", re.M),
    "rust": re.compile(r"^(?:pub\s+)?(?:async\s+)?fn\s+(\w+)\s*[<\(]", re.M),
    "php": re.compile(r"function\s+(\w+)\s*\(", re.M),
    "scala": re.compile(r"^\s*def\s+(\w+)", re.M),
}

METHOD_HINT = re.compile(
    r"^\s+(?:public|private|protected|async|static|export)?\s*(?:async\s+)?(\w+)\s*\([^;]*\)\s*\{?",
    re.M,
)

# skip common noise method names
SKIP_FUNCS = {
    "if", "for", "while", "switch", "catch", "return", "new", "get", "set",
    "from", "import", "export", "class", "interface", "struct", "type",
}


def scan_code_structure(
    root: Path,
    *,
    max_files: int = 4000,
    max_per_file: int = 80,
    code_bodies: bool = True,
    max_code_chars: int = 60_000,
) -> dict:
    """Scan modules, classes, functions and methods.

    ``code_bodies`` (default on) adds, for Python modules, what the retrieval lab
    found answers code questions: the module docstring, its UPPER_CASE constants
    with values, the module source (capped at ``max_code_chars``), and two-level
    "Used by" back-references (which functions in other modules use each name,
    and who reaches those). See docs/retrieval-lab.md.
    """
    root = root.resolve()
    py_sources: list[tuple[str, str, str]] = []  # (rel, module slug, text)
    modules: dict[str, dict] = {}
    classes: list[dict] = []
    functions: list[dict] = []
    methods: list[dict] = []
    n_files = 0

    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        lang = LANG.get(path.suffix.lower())
        if not lang:
            continue
        n_files += 1
        if n_files > max_files:
            break
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if len(text) > 400_000:
            continue
        rel = str(path.relative_to(root))
        mod_name = _module_name(rel, lang)
        mod_slug = slugify(mod_name.replace("/", "-").replace(".", "-"))
        if mod_slug not in modules:
            modules[mod_slug] = {
                "slug": mod_slug,
                "name": mod_name,
                "language": lang,
                "path": str(Path(rel).parent).replace("\\", "/"),
                "files": [],
                "test": _is_test_path(rel),
            }
        modules[mod_slug]["files"].append(rel)
        if code_bodies and lang == "python" and not _is_test_path(rel):
            py_sources.append((rel, mod_slug, text))

        crx = CLASS_RX.get(lang)
        if crx:
            for m in crx.finditer(text):
                cname = m.group(1)
                classes.append({
                    "slug": slugify(f"{mod_slug}-{cname}"),
                    "name": cname,
                    "module": mod_slug,
                    "module_name": mod_name,
                    "language": lang,
                    "path": rel,
                    "test": _is_test_path(rel),
                    "kind": "Class",
                })
                # methods inside class block (heuristic: indented defs after class)
                if lang == "python":
                    for mm in re.finditer(
                        rf"class\s+{re.escape(cname)}\b.*?(?=^class\s|\Z)",
                        text,
                        re.S | re.M,
                    ):
                        block = mm.group(0)
                        for dm in re.finditer(r"^\s+def\s+(\w+)\s*\(", block, re.M):
                            mname = dm.group(1)
                            if mname.startswith("__") and mname.endswith("__"):
                                continue
                            methods.append({
                                "slug": slugify(f"{mod_slug}-{cname}-{mname}"),
                                "name": mname,
                                "class": cname,
                                "module": mod_slug,
                                "language": lang,
                                "path": rel,
                                "test": _is_test_path(rel),
                            })

        frx = FUNC_RX.get(lang)
        if frx:
            count = 0
            for m in frx.finditer(text):
                groups = [g for g in m.groups() if g]
                if not groups:
                    continue
                fname = groups[0]
                if fname in SKIP_FUNCS or fname.startswith("_") and lang == "python":
                    # keep public-ish only for python dunder skip already
                    if fname.startswith("__"):
                        continue
                if lang == "python" and fname.startswith("_"):
                    continue
                functions.append({
                    "slug": slugify(f"{mod_slug}-{fname}"),
                    "name": fname,
                    "module": mod_slug,
                    "module_name": mod_name,
                    "language": lang,
                    "path": rel,
                    "test": _is_test_path(rel),
                })
                count += 1
                if count >= max_per_file:
                    break

    if code_bodies and py_sources:
        _enrich_python_modules(modules, py_sources, max_code_chars)

    return {
        "modules": list(modules.values()),
        "classes": classes[:5000],
        "functions": functions[:8000],
        "methods": methods[:8000],
        "file_count": n_files,
        "count": len(modules) + len(classes) + len(functions) + len(methods),
    }


# ---------- Python code bodies and Used-by back-references ----------


def _is_test_path(rel: str) -> bool:
    """Tests are left out of code bodies and Used-by lines (the lab measured the brain without them)."""
    parts = Path(rel).parts
    name = parts[-1]
    return any(p in ("tests", "test") for p in parts[:-1]) or name.startswith("test_") \
        or name.endswith("_test.py") or name == "conftest.py"


def _py_module_name(rel: str) -> str:
    return _module_name(rel, "python")


def _short_value(node: ast.AST, cap: int = 60) -> str:
    try:
        text = ast.unparse(node)
    except Exception:  # pragma: no cover - unparse failures are rare
        return "..."
    text = " ".join(text.split())
    return text if len(text) <= cap else text[: cap - 3] + "..."


def _constants(tree: ast.Module) -> list[str]:
    out = []
    for n in tree.body:
        target = None
        value = None
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            target, value = n.targets[0].id, n.value
        elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.value is not None:
            target, value = n.target.id, n.value
        if target and target.isupper() and len(target) > 1:
            out.append(f"{target} = {_short_value(value)}")
    return out


def _top_names(tree: ast.Module) -> list[str]:
    names: list[str] = []
    for n in tree.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            names.append(n.name)
        elif isinstance(n, ast.ClassDef):
            names.append(n.name)
            names += [
                m.name for m in n.body
                if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)) and not m.name.startswith("__")
            ]
        elif isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) \
                and n.targets[0].id.isupper():
            names.append(n.targets[0].id)
    return list(dict.fromkeys(names))


def _reference_index(trees: dict[str, ast.Module]) -> dict[str, set[str]]:
    """name -> {"module: Class.func", ...} for every Name / attribute use, by enclosing def."""
    refs: dict[str, set[str]] = {}
    for mod, tree in trees.items():
        def visit(node: ast.AST, where: str) -> None:
            for ch in ast.iter_child_nodes(node):
                w = where
                if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    w = f"{where}.{ch.name}" if where else ch.name
                    for b in getattr(ch, "bases", []):
                        nm = b.id if isinstance(b, ast.Name) else getattr(b, "attr", None)
                        if nm:
                            refs.setdefault(nm, set()).add(f"{mod}: {w} (subclass)")
                nm = ch.id if isinstance(ch, ast.Name) else ch.attr if isinstance(ch, ast.Attribute) else None
                if nm and not nm.startswith("__"):
                    refs.setdefault(nm, set()).add(f"{mod}: {w or '<module>'}")
                if isinstance(ch, ast.ImportFrom):
                    for a in ch.names:
                        refs.setdefault(a.name, set()).add(f"{mod}: import")
                visit(ch, w)

        visit(tree, "")
    return refs


def _package_prefix(mods: list[str]) -> str:
    """Common dotted package prefix (e.g. 'src.book_generator.') so Used-by lines stay short."""
    parts = [m.split(".") for m in mods if m and not m.endswith("__init__")]
    parts = [p for p in parts if len(p) > 1]
    if len(parts) < 2:
        return ""
    common = parts[0][:-1]
    for m in parts[1:]:
        i = 0
        while i < min(len(common), len(m) - 1) and common[i] == m[i]:
            i += 1
        common = common[:i]
    return ".".join(common) + "." if common else ""


def _users(refs: dict[str, set[str]], name: str, mod: str, prefix: str) -> list[str]:
    """Other modules' uses of `name`; an import line is dropped when that module also uses it."""
    raw = sorted(u for u in refs.get(name, ()) if not u.startswith(f"{mod}:"))
    used_in = {u.split(":")[0] for u in raw if not u.endswith(": import")}
    out = []
    for u in raw:
        umod, where = u.split(":", 1)
        if where.strip() == "import" and umod in used_in:
            continue
        short = umod[len(prefix):] if prefix and umod.startswith(prefix) else umod
        out.append(f"{short}:{where}")
    return out


def used_by_lines(tree: ast.Module, mod: str, refs: dict[str, set[str]], prefix: str = "") -> list[str]:
    """Two-level back-references: who uses each public name, then who reaches those users."""
    lines: list[str] = []
    for nm in _top_names(tree):
        users = _users(refs, nm, mod, prefix)
        if not users:
            continue
        more = f" (+{len(users) - 12} more)" if len(users) > 12 else ""
        lines.append(f"- `{nm}` used by: " + "; ".join(users[:12]) + more)
        second: list[str] = []
        for u in users[:12]:
            if u.endswith((": import", "<module>")):
                continue
            umod_short, where = u.split(":", 1)
            caller = where.strip().replace(" (subclass)", "").split(".")[-1]
            umod = umod_short if not prefix or umod_short.startswith(prefix) else prefix + umod_short
            for v in _users(refs, caller, umod, prefix):
                if v not in second and v not in users and not v.endswith(": import"):
                    second.append(v)
        if second:
            lines.append(
                "  - then reached from: " + "; ".join(second[:15])
                + (f" (+{len(second) - 15} more)" if len(second) > 15 else "")
            )
    return lines


def _enrich_python_modules(modules: dict[str, dict], sources: list[tuple[str, str, str]], cap: int) -> None:
    trees: dict[str, ast.Module] = {}
    parsed: list[tuple[str, str, str, str, ast.Module]] = []
    for rel, slug, text in sources:
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError):
            continue
        mod = _py_module_name(rel)
        trees[mod] = tree
        parsed.append((rel, slug, mod, text, tree))
    refs = _reference_index(trees)
    prefix = _package_prefix(list(trees))
    for rel, slug, mod, text, tree in parsed:
        m = modules.get(slug)
        if m is None:
            continue
        doc = (ast.get_docstring(tree) or "").strip()
        first_class = next((n for n in tree.body if isinstance(n, ast.ClassDef)), None)
        summary = doc.split("\n")[0].strip() or (
            (ast.get_docstring(first_class) or "").strip().split("\n")[0].strip() if first_class else ""
        )
        code = text if len(text) <= cap else text[:cap] + "\n# ... (truncated)\n"
        sections = m.setdefault("python", [])
        sections.append({
            "path": rel,
            "module": mod,
            "summary": summary,
            "docstring": doc,
            "symbols": _top_names(tree)[:40],
            "constants": _constants(tree)[:60],
            "used_by": used_by_lines(tree, mod, refs, prefix),
            "code": code,
        })


def _module_name(rel: str, lang: str) -> str:
    p = Path(rel)
    parts = list(p.parts[:-1])
    stem = p.stem
    if lang == "python":
        if stem != "__init__":
            parts = parts + [stem]
        return ".".join(parts) if parts else stem
    if lang in ("java", "kotlin", "csharp", "scala"):
        return ".".join(parts + [stem]) if parts else stem
    if lang == "go":
        return "/".join(parts) if parts else stem
    # js/ts — path without extension
    return "/".join(parts + [stem]) if parts else stem


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Scan modules/classes/functions")
    p.add_argument("--root", default=".")
    p.add_argument("--json", action="store_true")
    p.add_argument("--no-code-bodies", action="store_true",
                   help="skip Python code bodies, constants and Used-by back-references")
    args = p.parse_args(argv)
    data = scan_code_structure(Path(args.root), code_bodies=not args.no_code_bodies)
    if args.json:
        print(json.dumps(data, indent=2))
    else:
        print(f"Files: {data['file_count']}")
        print(f"  modules:   {len(data['modules'])}")
        print(f"  classes:   {len(data['classes'])}")
        print(f"  methods:   {len(data['methods'])}")
        print(f"  functions: {len(data['functions'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
