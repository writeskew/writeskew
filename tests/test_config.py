from pathlib import Path

from writeskew.core.config import load
from writeskew.core.models import IdentityMode


def test_defaults_without_file(tmp_path: Path) -> None:
    cfg = load(tmp_path)
    assert cfg.app.workers == 4
    assert cfg.scan.identities == [IdentityMode.SAME_USER, IdentityMode.MANY_USERS]


def test_burst_defaults_follow_adr_0003(tmp_path: Path) -> None:
    """Detect with 2 copies, up to 10 bursts; one 20-copy burst shows the impact."""
    scan = load(tmp_path).scan
    assert (scan.burst_size, scan.bursts, scan.impact_size, scan.settle_ms) == (2, 10, 20, 100)


def test_settle_ms_override(tmp_path: Path) -> None:
    (tmp_path / "writeskew.toml").write_text("[scan]\nsettle_ms = 150\n", encoding="utf-8")
    assert load(tmp_path).scan.settle_ms == 150


def test_prd_example(tmp_path: Path) -> None:
    (tmp_path / "writeskew.toml").write_text(
        '[app]\ncompose = "docker-compose.yml"\nservice = "api"\nworkers = 4\n\n'
        '[scan]\nburst_size = 20\nbursts = 10\nidentities = ["same-user", "many-users"]\n\n'
        '[[boundary]]\nroute = "POST /checkout"\nset = { "books.stock" = 1 }\n\n'
        '[[rule]]\nname = "stock never below zero"\n'
        'sql = "SELECT count(*) = 0 FROM books WHERE stock < 0"\n'
    )
    cfg = load(tmp_path)
    assert cfg.boundary[0].set == {"books.stock": 1}
    assert cfg.rule[0].name == "stock never below zero"
