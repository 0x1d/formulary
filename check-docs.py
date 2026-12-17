#!/usr/bin/env python3
"""Check documents against the Formulary standard (README.md in this repository).

Usage:
  check-docs.py                     check the workspace in the current directory
  check-docs.py DIR ID_PREFIX       check one docs folder, e.g. docs home/sensor

Checks: front matter fields, id equals path, relative links resolve,
ids named in depends / related / documents / includes / parent / models exist, plain ASCII text,
and every property (INV-NN, LIV-NN) has its operator in a listed model, is named in that
model's .cfg, and has a VER row.
"""
import pathlib
import re
import sys

SKIP_DIRS = {"templates", "guides", "reference", "node_modules"}
REQUIRED = ["id", "title", "type", "owner", "date"]
TREE_CHARS = "├└│─"


def front_matter(text):
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    return m.group(1) if m else None


def field(fm, key):
    m = re.search(rf"^{key}: (.*)$", fm, re.M)
    return m.group(1).strip() if m else None


def check_models(root, prefix, models, errors):
    for path in sorted(root.rglob("*.tla")):
        rel = path.relative_to(root)
        if SKIP_DIRS & set(rel.parts) or path.parent.name != "models":
            continue
        if path.stem.endswith("_TTrace") or "_TTrace_" in path.stem:
            continue
        text = path.read_text()
        if re.search(r"[^\x00-\x7F]", text):
            errors.append(f"{path}: text is not plain ASCII")
        if not re.search(rf"^-+ *MODULE {re.escape(path.stem)} *-+", text, re.M):
            errors.append(f"{path}: module name is not {path.stem}")
        cfg = path.with_suffix(".cfg")
        if not cfg.exists():
            errors.append(f"{path}: no {cfg.name} next to it")
        models["/".join([prefix] + list(rel.with_suffix("").parts))] = (path, text, cfg.read_text() if cfg.exists() else "")


def check_properties(docs, models, errors):
    ver_text = "\n".join(text for _, fm, text in docs if field(fm, "type") == "VER")
    for where, fm, text in docs:
        props = re.findall(r"^\| ((?:INV|LIV)-\d+)( \*\*(?:Planned|Withdrawn)\*\*)?", text, re.M)
        if not props:
            continue
        m = re.search(r"^models: \[(.*)\]$", fm, re.M)
        listed = [r.strip() for r in m.group(1).split(",") if r.strip()] if m else []
        if not listed:
            errors.append(f"{where}: defines properties but lists no models")
            continue
        owner = field(fm, "owner")
        for prop, marker in props:
            if marker:
                continue
            op = prop.replace("-", "_")
            found = [mid for mid in listed if mid in models and re.search(rf"^{op}\s*==", models[mid][1], re.M)]
            if not found:
                errors.append(f"{where}: {prop} has no operator {op} in its models")
            elif not any(re.search(rf"\b{op}\b", models[mid][2]) for mid in found):
                errors.append(f"{where}: {prop} is not checked in the .cfg of its model")
            if f"{owner}/{prop}" not in ver_text:
                errors.append(f"{where}: {owner}/{prop} has no VER row")


def check_root(root, prefix, ids, docs, errors):
    for path in sorted(root.rglob("*.md")):
        rel = path.relative_to(root)
        if SKIP_DIRS & set(rel.parts) or path.name == "AGENTS.md":
            continue
        text = path.read_text()
        where = str(path)
        if re.search(rf"[^\x00-\x7F{TREE_CHARS}]", text):
            errors.append(f"{where}: text is not plain ASCII")
        for m in re.finditer(r"\]\(([^)\s<>#]+)(#[^)]*)?\)", text):
            target = m.group(1)
            if not re.match(r"https?:|mailto:", target) and not (path.parent / target).exists():
                errors.append(f"{where}: broken link {target}")
        fm = front_matter(text)
        if fm is None:
            errors.append(f"{where}: no front matter")
            continue
        for key in REQUIRED:
            if not field(fm, key):
                errors.append(f"{where}: front matter lacks {key}")
        parts = list(rel.with_suffix("").parts)
        if parts[-1] == "README":
            parts = parts[:-1]
        want = "/".join([prefix] + parts)
        if field(fm, "id") != want:
            errors.append(f"{where}: id is {field(fm, 'id')}, path says {want}")
        ids[field(fm, "id")] = where
        docs.append((where, fm, text))


def main(argv):
    ids, docs, errors, models = {}, [], [], {}
    if len(argv) == 3:
        roots = [(pathlib.Path(argv[1]), argv[2])]
        system = argv[2].split("/")[0]
    else:
        ws = pathlib.Path(".")
        manifest = front_matter((ws / "docs" / "README.md").read_text())
        system = field(manifest, "id")
        roots = [(ws / "docs", system)]
        roots += [(p, f"{system}/{p.parent.name}") for p in sorted(ws.glob("projects/*/docs"))]
        roots += [(p, f"{system}/packages/{p.parent.name}") for p in sorted(ws.glob("packages/*/docs"))]
    for root, prefix in roots:
        check_root(root, prefix, ids, docs, errors)
        check_models(root, prefix, models, errors)
    check_properties(docs, models, errors)
    local = tuple(prefix + "/" for _, prefix in roots) + tuple(prefix for _, prefix in roots)
    for where, fm, _ in docs:
        refs = []
        for m in re.finditer(r"^\s*(?:depends|related|documents|implements|includes|models): \[(.*)\]$", fm, re.M):
            refs += [r.strip() for r in m.group(1).split(",") if r.strip()]
        if field(fm, "parent"):
            refs.append(field(fm, "parent"))
        for ref in refs:
            is_item = re.search(r"/[A-Z]+-\d+$", ref)
            if ref not in ids and ref not in models and not is_item and ref.startswith(local):
                errors.append(f"{where}: {ref} does not exist")
    for e in errors:
        print(e)
    print(f"{len(ids)} documents and {len(models)} models checked, {len(errors)} problems")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
