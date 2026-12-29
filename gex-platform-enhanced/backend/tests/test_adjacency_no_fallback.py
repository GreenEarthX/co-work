"""B5 (brief 17 Dec 2026): FALLBACK_COHORTS is disconnected. No path reaches a
screen with its invented numbers. No database: metadata is monkeypatched."""
import ast
import pathlib

import pytest

from app.api.v1 import adjacency as adj

SRC = pathlib.Path(adj.__file__).read_text()
INVENTED = {1.22, 1.38, 1.55, 1.18, 1.32, 1.48, 1.41, 1.60}


def test_nothing_reads_the_fallback_table_but_its_definition():
    tree = ast.parse(SRC)
    reads = [n for n in ast.walk(tree) if isinstance(n, ast.Name)
             and n.id == "FALLBACK_COHORTS" and isinstance(n.ctx, ast.Load)]
    assert reads == [], "FALLBACK_COHORTS is read again; B5 disconnected it"
    assert "FALLBACK_COHORTS" in SRC, "kept, not deleted, until JML approves"


def _meta(mol="H2", jur="IN", cert="UNKNOWN"):
    return {"molecule": mol, "jurisdiction": jur, "certifier_ecosystem": cert}


@pytest.fixture
def no_corpus(monkeypatch):
    from app.core import external_corpus as xc
    monkeypatch.setattr(xc, "init_db", lambda: None)
    monkeypatch.setattr(xc, "density", lambda *_a, **_k: {"density": None})


def test_a_project_with_no_peers_gets_no_comparison_and_zeros(monkeypatch, no_corpus):
    monkeypatch.setattr(adj, "_lookup_project_metadata", lambda p: _meta())
    monkeypatch.setattr(adj, "_get_all_project_metas", lambda conn=None: {"p": _meta()})
    r = adj.get_adjacency_benchmark("p")
    assert r.cohort_n == 0 and r.confidence_flag is True
    assert (r.cohort_dscr_p25, r.cohort_dscr_p50, r.cohort_dscr_p75, r.cohort_tie_p50) == (0, 0, 0, 0)
    assert r.basis.startswith("NO_COMPARISON")
    assert not ({r.cohort_dscr_p50, r.cohort_tie_p50} & INVENTED)


def test_the_cache_is_never_read(monkeypatch, no_corpus):
    """Old cache rows hold invented numbers and cannot be told from observed ones."""
    def boom(*_a, **_k):
        raise AssertionError("the route touched sqlite")
    monkeypatch.setattr(adj.sqlite3, "connect", boom)
    monkeypatch.setattr(adj, "_lookup_project_metadata", lambda p: _meta())
    monkeypatch.setattr(adj, "_get_all_project_metas", lambda conn=None: {"p": _meta()})
    assert adj.get_adjacency_benchmark("p").basis.startswith("NO_COMPARISON")


def test_observed_peers_give_density_only_dscr_stays_zero(monkeypatch, no_corpus):
    metas = {f"q{i}": _meta() for i in range(5)}
    metas["p"] = _meta()
    monkeypatch.setattr(adj, "_lookup_project_metadata", lambda p: _meta())
    monkeypatch.setattr(adj, "_get_all_project_metas", lambda conn=None: metas)
    r = adj.get_adjacency_benchmark("p")
    assert r.cohort_n == 5 and r.confidence_flag is False
    assert r.cohort_dscr_p50 == 0.0 and r.cohort_tie_p50 == 0.0
    assert r.basis.startswith("PLATFORM_COHORT")
