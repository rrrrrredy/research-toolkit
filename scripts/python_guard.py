"""Give unsupported CLI interpreters a verified local alternative, without switching."""
import os
from pathlib import Path
import subprocess
import sys


def candidates():
    # Do not execute a relative PATH entry or a program in the invoking directory.
    cwd = Path.cwd().resolve()
    dirs = [Path(d) for d in os.get_exec_path() if os.path.isabs(d)]
    if os.name != "nt":
        dirs.extend([Path("/usr/local/bin"), Path("/opt/homebrew/bin")])
    dirs = [d for d in dict.fromkeys(dirs) if d.resolve() != cwd and d.name != "WindowsApps"]
    suffix = ".exe" if os.name == "nt" else ""
    for name in [*(f"python3.{v}" for v in range(15, 9, -1)), "python3", "python"]:
        for directory in dirs:
            yield directory / (name + suffix)
    if sys.platform == "darwin":
        yield from Path("/Library/Frameworks/Python.framework/Versions").glob("3.*/bin/python3")


def find_python(paths):
    for path in paths:
        try:
            if not path.is_absolute() or not str(path).isprintable() or not path.is_file():
                continue
            probe = subprocess.run([str(path), "-I", "-S", "-B", "-c",
                                    "import sys; print(int(sys.version_info >= (3, 10)))"],
                                   stdin=subprocess.DEVNULL, capture_output=True, timeout=2)
            if probe.returncode == 0 and probe.stdout.strip() == b"1":
                return path
        except (OSError, subprocess.TimeoutExpired):
            continue
    return None


def version_error():
    try:
        path = find_python(candidates())
    except (OSError, RuntimeError):
        path = None
    hint = f"Run with {path}." if path else "Run with a newer interpreter such as /usr/local/bin/python3."
    return f"Python {sys.version.split()[0]} detected. Research Toolkit requires Python 3.10+. {hint}"
