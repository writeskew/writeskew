from pathlib import Path

from writeskew.core.config import load
from writeskew.core.models import IdentityMode


def test_defaults_without_file(tmp_path: Path) -> None:
    cfg = load(tmp_path)
    assert cfg.app.workers == 4
    assert cfg.scan.identities == [IdentityMode.SAME_USER, IdentityMode.MANY_USERS]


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
