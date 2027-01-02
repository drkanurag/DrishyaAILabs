from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _pins(path: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in (ROOT / path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "==" not in line:
            continue
        name, version = line.split("==", 1)
        out[name.strip().lower()] = version.strip()
    return out


def test_docker_runtime_pins_match_requirements_runtime() -> None:
    assert _pins("requirements-runtime.txt") == _pins("docker/runtime.txt")


def test_runtime_requirements_are_fully_pinned() -> None:
    for path in ("requirements-runtime.txt", "docker/runtime.txt"):
        for line in (ROOT / path).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith(("#", "-r")):
                assert "==" in line, f"{path}: {line!r} is not pinned with =="
