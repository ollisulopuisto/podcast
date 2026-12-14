"""Without mlx (Linux) the modules in ``mlx_modules.NEEDS_MLX`` are not collected."""

from __future__ import annotations

import os
import tempfile

from mlx_modules import NEEDS_MLX

# Testit eivät lue eivätkä kirjoita käyttäjän välimuistia, eikä toisen ajon tulos
# tule välimuistista (``stem_cache``). Istunnon alussa eikä fixturessa: moduulin
# laajuiset fixturet miksaavat ennen funktiokohtaisia. Välimuistin omat testit
# kytkevät sen päälle omaan kansioonsa.
os.environ["AUTOMIXER_CACHE"] = "0"
os.environ["AUTOMIXER_CACHE_DIR"] = tempfile.mkdtemp(prefix="automixer-test-cache-")


def _has_mlx() -> bool:
    try:
        import mlx.core  # noqa: F401
    except ImportError:
        return False
    return True


collect_ignore = [] if _has_mlx() else list(NEEDS_MLX)


def pytest_report_header(config):
    if collect_ignore:
        return f"mlx is not importable: not collected here: {', '.join(collect_ignore)}"
    return None
