#!/usr/bin/env python3
"""Read-only package checks for this collection's small Markdown/YAML dialect."""
import argparse
import json
import re
import stat
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
LINK = re.compile(r"\]\(([^)\n]*)\)")
# Commands in a guide run from the skill root, even in references/*.md.
SCRIPT = re.compile(r"""(?<![\w-])([^\s`"'()<>]*scripts/[^\s`"'()<>]*\.py)\b""")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def physical_directory(path):
    path = path.absolute()
    require(".." not in path.parts, f"use a physical path without '..': {path}")
    for part in reversed([path, *path.parents]):
        require(not part.is_symlink(), f"symlink: {part}")
    require(path.is_dir(), f"expected a directory: {path}")
    return path


def files(directory):
    """Inventory before opening anything. Compare names exactly even on macOS."""
    for child in sorted(directory.iterdir()):
        mode = child.lstat().st_mode
        if stat.S_ISDIR(mode):
            yield from files(child)
        else:
            require(stat.S_ISREG(mode), f"symlink or special file: {child}")
            yield child


def fields(lines, keys, indent=""):
    # Deliberately accept only the flat string fields used in this repo.
    result = {}
    for line in lines:
        match = re.fullmatch(indent + r"([a-z_]+): +(.+)", line)
        require(match, "expected one key: value per line with consistent indentation")
        key, value = match.groups()
        require(key in keys and key not in result, f"unknown or duplicate key: {key}")
        if value.startswith('"'):
            value = json.loads(value)
        else:
            require(re.match(r"[A-Za-z0-9]", value) and ": " not in value and " #" not in value
                    and not value.endswith(":") and value.lower() not in
                    {"true", "false", "yes", "no", "on", "off", "null"} and not value.isnumeric(),
                    f"quote ambiguous value for {key} with JSON double quotes")
        require(value.strip() and value.isprintable(), f"empty or multiline {key}")
        result[key] = value
    require(result.keys() == keys, f"missing fields: {sorted(keys - result.keys())}")
    return result


def manifests(name, markdown, interface):
    lines = markdown.splitlines()
    require(lines[:1] == ["---"] and "---" in lines[1:], "missing SKILL.md front matter")
    end = lines.index("---", 1)
    meta = fields(lines[1:end], {"name", "description"})
    require(meta["name"] == name, "manifest name must match folder")
    require(len(meta["description"]) <= 1024, "description too long")
    require(any(line.strip() for line in lines[end + 1:]), "missing instructions")
    lines = interface.splitlines()
    require(lines[:1] == ["interface:"], "expected interface: in agents/openai.yaml")
    ui = fields(lines[1:], {"display_name", "short_description", "default_prompt"}, "  ")
    require(re.findall(r"\$([\w-]+)", ui["default_prompt"]) == [name],
            f"default_prompt must invoke ${name}")


def links(text):
    for raw in LINK.findall(text):
        if raw.startswith(("https://", "http://", "#")):
            continue
        yield raw.partition("#")[0]


def relative(target):
    require(all(p not in {"", ".", ".."} for p in target.split("/"))
            and re.fullmatch(r"[\w./ -]+", target), f"unsafe local reference: {target!r}")
    return Path(target)


def validate_skill(directory):
    directory = physical_directory(directory)
    name = directory.name
    require(directory.parent.name == "skills" and len(name) <= 64 and NAME.fullmatch(name),
            f"expected skills/<lowercase-name>: {directory}")
    package = {p.relative_to(directory) for p in files(directory)}
    for required in ("SKILL.md", "agents/openai.yaml"):
        require(Path(required) in package, f"missing {required}")
    markdown = (directory / "SKILL.md").read_text(encoding="utf-8")
    manifests(name, markdown, (directory / "agents/openai.yaml").read_text(encoding="utf-8"))
    todo = [Path("SKILL.md")]
    seen = set()
    while todo:
        page = todo.pop()
        if page in seen:
            continue
        seen.add(page)
        if page.suffix != ".md":
            continue
        text = (directory / page).read_text(encoding="utf-8")
        targets = [page.parent / relative(link) for link in links(text)]
        targets.extend(relative(script) for script in SCRIPT.findall(text))
        for target in targets:
            require(target in package, f"{page}: missing file {target}")
            todo.append(target)
    for path in sorted(package - seen):
        if path.parent.name == "__pycache__" and path.suffix == ".pyc":
            continue
        require(path.parts[0] not in {"references", "scripts", "fixtures"},
                f"unreferenced file: {path}")
    print(f"OK skills/{name}")


def validate_collection(root):
    skills = physical_directory(root / "skills")
    folders = sorted(skills.iterdir())
    require(folders, "empty skills directory")
    for folder in folders:
        try:
            validate_skill(folder)
        except ValueError as exc:
            raise ValueError(f"{folder.name}: {exc}") from exc
    readme = root / "README.md"
    require(stat.S_ISREG(readme.lstat().st_mode), "expected a regular README.md")
    targets = set(links(readme.read_text(encoding="utf-8")))
    for folder in folders:
        require(f"skills/{folder.name}/SKILL.md" in targets, f"missing README entry: {folder.name}")
    for target in targets:
        path = root / relative(target.removesuffix("/"))
        physical_directory(path.parent)
        require(not path.is_symlink() and path.exists(), f"broken README link: {target}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--skill-dir", help="check one staged skills/<name> folder instead")
    args = parser.parse_args()
    try:
        if args.skill_dir is None:
            validate_collection(ROOT)
        else:
            require(args.skill_dir.strip(), "missing skill directory")
            validate_skill(Path(args.skill_dir))
    except (OSError, ValueError) as error:
        parser.error(str(error))
