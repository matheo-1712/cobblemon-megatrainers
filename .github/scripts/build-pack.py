"""Build the pack as a .zip (datapack + resource pack) and a .jar (for mods/), then check both.

Usage: build-pack.py [VERSION]

Without VERSION, the default from .github/release.properties is used. The files land in
build/libs/<archive_name>-<version>.zip and .jar, with the same contents.

What fails the build:
  - a JSON file that does not parse, or a pack.mcmeta without pack_format;
  - a trainer whose name or message key is missing from a lang file;
  - a skin texture that is not in the pack;
  - the zip and the jar not holding the same files.

What only warns: a trainer with an empty team (it cannot battle yet).
"""

import json
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[2]
# Only these go in the archive: the README, SHODOWNTEAM and the IDE files stay out.
INCLUDED = ["pack.mcmeta", "data", "assets"]
LANGS = ["en_us", "fr_fr"]


def read_properties(path):
    props = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            props[key.strip()] = value.strip()
    return props


def pack_files():
    files = []
    for entry in INCLUDED:
        path = ROOT / entry
        if path.is_file():
            files.append(path)
        elif path.is_dir():
            files.extend(p for p in sorted(path.rglob("*")) if p.is_file())
        else:
            raise SystemExit(f"error: {entry} is missing from the pack")
    return files


def load_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError(f"{path.relative_to(ROOT).as_posix()}: invalid JSON ({e})")


def check(files):
    errors, warnings = [], []
    parsed = {}
    for path in files:
        if path.suffix in (".json", ".mcmeta"):
            try:
                parsed[path] = load_json(path)
            except ValueError as e:
                errors.append(str(e))

    meta = parsed.get(ROOT / "pack.mcmeta", {})
    if not isinstance(meta.get("pack", {}).get("pack_format"), int):
        errors.append("pack.mcmeta: pack.pack_format is missing")

    # Every namespace's lang files, merged per language.
    langs = {lang: {} for lang in LANGS}
    for lang in LANGS:
        found = [p for p in parsed if p.parent.name == "lang" and p.stem == lang]
        if not found:
            errors.append(f"no {lang}.json lang file")
        for p in found:
            langs[lang].update(parsed[p])

    def need_key(key, where):
        for lang in LANGS:
            if key not in langs[lang]:
                errors.append(f"{where}: {key} is missing from {lang}.json")

    for path, data in parsed.items():
        rel = path.relative_to(ROOT).as_posix()
        if "/cobblemontrainers/" not in rel or not isinstance(data, dict):
            continue
        if path.name == "category.json":
            if "name" in data:
                need_key(data["name"], rel)
            continue

        if "name" in data:
            need_key(data["name"], rel)
        for key in (data.get("messages") or {}).values():
            need_key(key, rel)

        skin = data.get("skin") or {}
        if skin.get("type") == "texture" and ":" in skin.get("value", ""):
            namespace, texture = skin["value"].split(":", 1)
            if not (ROOT / "assets" / namespace / texture).is_file():
                errors.append(f"{rel}: skin {skin['value']} is not in the pack")

        if not data.get("team"):
            warnings.append(f"{rel}: empty team, this trainer cannot battle")

    return errors, warnings


def write_archive(target, files):
    target.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(target, "w", ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, path.relative_to(ROOT).as_posix())


def verify_archives(zip_path, jar_path, files):
    expected = sorted(p.relative_to(ROOT).as_posix() for p in files)
    contents = []
    for path in (zip_path, jar_path):
        with ZipFile(path) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)):
                raise SystemExit(f"error: duplicate entries in {path.name}")
            if "pack.mcmeta" not in names:
                raise SystemExit(f"error: pack.mcmeta is not at the root of {path.name}")
            contents.append({n: archive.read(n) for n in names})
    if sorted(contents[0]) != expected or contents[0] != contents[1]:
        raise SystemExit("error: the zip and the jar do not hold the same files")


def main():
    props = read_properties(ROOT / ".github" / "release.properties")
    version = sys.argv[1] if len(sys.argv) > 1 else props["version"]
    name = props.get("archive_name", "megatrainers")

    files = pack_files()
    errors, warnings = check(files)
    # GitHub Actions turns these lines into annotations; locally they read as plain messages.
    for w in warnings:
        print(f"::warning::{w}")
    for e in errors:
        print(f"::error::{e}")
    if errors:
        raise SystemExit(f"{len(errors)} error(s), nothing was built")

    out = ROOT / "build" / "libs"
    zip_path = out / f"{name}-{version}.zip"
    jar_path = out / f"{name}-{version}.jar"
    write_archive(zip_path, files)
    write_archive(jar_path, files)
    verify_archives(zip_path, jar_path, files)
    print(f"Built {zip_path.name} and {jar_path.name} ({len(files)} files, {len(warnings)} warning(s))")


if __name__ == "__main__":
    main()
