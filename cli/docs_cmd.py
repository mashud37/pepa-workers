"""Write the documentation site's pages for the released apps only: the console's guides, the news, and each app's commands as it ships."""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from bundle import archive, manifest

from . import ui

DOCS_FOLDER = manifest.ROOT / "docs"
COMMANDS_FOLDER = DOCS_FOLDER / "commands"
GUIDES_FOLDER = manifest.ROOT / "workers" / "pepa-console" / "guides"
SITE_FILE = DOCS_FOLDER / "_quarto.yml"
HELP_SECONDS = 180


def help_text(app_name, folder, words):
    """What `<app> <words> --help` prints from the app's shipped files, named the way an installed user types it.

    Raises:
        SystemExit: the help did not print.
    """
    asked = [sys.executable, "manage.py", *words, "--help"]
    ran = subprocess.run(asked, cwd=folder, capture_output=True, text=True, encoding="utf-8", timeout=HELP_SECONDS)
    if ran.returncode != 0:
        raise SystemExit(f"{app_name} {' '.join(words)} --help failed:\n{ran.stderr}")
    shift = len("python manage.py") - len(app_name)
    usage, gap, rest = ran.stdout.partition("\n\n")
    usage = usage.replace("\n" + " " * shift, "\n")
    text = usage + gap + rest
    return text.replace("python manage.py", app_name).rstrip()


def subcommands(top_help):
    """The subcommand names listed in an app's top-level help, in the order it lists them."""
    for line in top_help.splitlines():
        text = line.strip()
        if text.startswith("{") and text.endswith("}"):
            return text[1:-1].split(",")
    return []


def commands_page(app_name, folder):
    """One app's commands page: its top-level help, then each subcommand's help under its own heading."""
    top_help = help_text(app_name, folder, [])
    lines = [f"# {app_name} commands", "", "```text", top_help, "```"]
    for name in subcommands(top_help):
        lines.extend(["", f"## {name}", "", "```text", help_text(app_name, folder, [name]), "```"])
    return "\n".join(lines) + "\n"


def shipped_copy(name, entry, into, commit):
    """One app's files as the package ships them, in a folder of their own."""
    folder = into / name
    archive.export(name, folder, commit)
    archive.drop(folder, entry["leave_out"])
    return folder


def check_site_menu(unreleased):
    """Refuse a site menu that still names an app the package does not ship.

    Raises:
        SystemExit: _quarto.yml names an unreleased app.
    """
    menu = SITE_FILE.read_text(encoding="utf-8")
    named = [name for name in unreleased if f"{name}.md" in menu]
    if named:
        raise SystemExit(f"docs/_quarto.yml still names {', '.join(named)}, which the package does not ship.")


def copy_guides(unreleased):
    """Copy the guides of the released apps and the general ones, and the news, into the site folder; remove pages of unreleased apps.

    Returns:
        the number of files copied.
    """
    copied = 0
    for guide in sorted(GUIDES_FOLDER.glob("*.md")):
        if guide.stem in unreleased:
            continue
        shutil.copy(guide, DOCS_FOLDER / guide.name)
        copied += 1
    for name in unreleased:
        (DOCS_FOLDER / f"{name}.md").unlink(missing_ok=True)
        (COMMANDS_FOLDER / f"{name}.md").unlink(missing_ok=True)
    shutil.copy(manifest.ROOT / "NEWS.md", DOCS_FOLDER / "news.md")
    return copied + 1


def run():
    """Write every generated page of the site, then say how to render it."""
    apps = manifest.load()["apps"]
    released = [name for name, entry in apps.items() if entry["released"]]
    unreleased = [name for name, entry in apps.items() if not entry["released"]]
    check_site_menu(unreleased)

    ui.step("Plan")
    ui.info("Step 1/2: Copy the guides and the news")
    ui.info(f"Step 2/2: Write a commands page for {len(released)} released app(s), from the files each ships")

    ui.step("Step 1/2: Guides and news")
    ui.ok(f"{copy_guides(unreleased)} page(s) copied into {DOCS_FOLDER}")

    ui.step(f"Step 2/2: Commands  [{len(released)} app(s)]")
    COMMANDS_FOLDER.mkdir(exist_ok=True)
    commit = archive.working_tree_commit()
    with tempfile.TemporaryDirectory() as temporary:
        for number, name in enumerate(released, 1):
            ui.info(f"[{number}/{len(released)}] {name}")
            folder = shipped_copy(name, apps[name], Path(temporary), commit)
            (COMMANDS_FOLDER / f"{name}.md").write_text(commands_page(name, folder), encoding="utf-8")

    ui.step("Done")
    ui.ok("Render the site with: quarto render docs")
    return 0
