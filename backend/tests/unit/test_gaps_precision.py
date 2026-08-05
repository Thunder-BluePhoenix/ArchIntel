"""Regression tests for false-positive patterns found by the real-repo benchmark
(scripts/bench_real.py on pallets/flask, bench/flask.labels.csv). Each test pins one pattern
that used to fire and must not; a few pin the true positive that must still fire."""

from __future__ import annotations

from archintel.core.gaps.base import GapContext
from archintel.core.gaps.consistency import (
    ContractDriftDetector,
    DocstringDriftDetector,
    TestCodeDriftDetector,
)
from archintel.core.gaps.coverage import (
    AlwaysPassingTestDetector,
    OrphanDetector,
    UndocumentedDetector,
    UnusedImportDetector,
    UntestedDetector,
)
from archintel.core.gaps.infrastructure import EnvVarUndocumentedDetector
from archintel.core.gaps.optimization import SecurityPatternDetector
from archintel.core.gaps.runner import default_detectors, run_detectors
from archintel.core.models.chunk import Chunk, ChunkType, Language


def ck(sp, *, t=ChunkType.FUNCTION, file="pkg/m.py", code="", lines=(1, 3), exported=False,
       doc=None, sig="()", parent=None, bases=None, imports=None, calls_out=None,
       decorators=None, lang=Language.PYTHON, churn=None) -> Chunk:
    return Chunk(
        chunk_id=sp, repo_id="r", type=t, name=sp.split(".")[-1], file=file, language=lang,
        code=code or f"def {sp.split('.')[-1]}():\n    return 1", symbol_path=sp,
        start_line=lines[0], end_line=lines[1], content_hash="h" + sp, is_exported=exported,
        docstring=doc, signature=sig, parent_symbol=parent, base_classes=bases or [],
        imports=imports or [], calls_out=calls_out or [], decorators=decorators or [],
        churn_count=churn,
    )


def ctx(*chunks):
    return GapContext.build("r", list(chunks))


# ── orphan ──
def test_orphan_not_flagged_when_passed_as_value():
    helper = ck("pkg.m._make_timedelta")
    user = ck("pkg.m.App", t=ChunkType.CLASS, code="class App:\n    conv = _make_timedelta",
              lines=(10, 12))
    assert OrphanDetector().detect(ctx(helper, user)) == []


def test_orphan_skips_dunders_and_decorated():
    init = ck("pkg.m.C.__init__", t=ChunkType.METHOD)
    route = ck("pkg.m.index", decorators=["app.route('/')"])
    assert OrphanDetector().detect(ctx(init, route)) == []


def test_orphan_ignores_mentions_inside_its_own_class_body():
    cls = ck("pkg.m.C", t=ChunkType.CLASS, lines=(1, 6),
             code="class C:\n    x = 1\n\n    def _dead(self):\n        return 1\n")
    dead = ck("pkg.m.C._dead", t=ChunkType.METHOD, lines=(4, 5), parent="pkg.m.C",
              code="def _dead(self):\n        return 1")
    gaps = OrphanDetector().detect(ctx(cls, dead))
    assert [g.primary_chunk_id for g in gaps] == ["pkg.m.C._dead"]


# ── untested ──
def test_untested_counts_transitive_and_name_mentions_from_tests():
    deep = ck("pkg.m.preprocess", exported=True)
    mid = ck("pkg.m.dispatch", exported=True, calls_out=["pkg.m.preprocess"])
    test = ck("tests.test_m.test_dispatch", t=ChunkType.TEST, file="tests/test_m.py",
              calls_out=["pkg.m.dispatch"], code="def test_dispatch():\n    assert dispatch()")
    named = ck("pkg.m.get_serializer", exported=True)
    test2 = ck("tests.test_s.test_session", t=ChunkType.TEST, file="tests/test_s.py",
               code="def test_session():\n    assert app.get_serializer(app)")
    assert UntestedDetector().detect(ctx(deep, mid, test, named, test2)) == []


def test_untested_skips_abstract_and_non_library():
    abstract = ck("pkg.m.View.dispatch", t=ChunkType.METHOD, exported=True,
                  code="def dispatch(self):\n    raise NotImplementedError()")
    example = ck("examples.app.views.add", exported=True, file="examples/app/views.py")
    assert UntestedDetector().detect(ctx(abstract, example)) == []


def test_untested_still_flags_truly_untested():
    lonely = ck("pkg.m.lonely", exported=True)
    assert len(UntestedDetector().detect(ctx(lonely))) == 1


# ── undocumented ──
def test_undocumented_skips_override_of_documented_base():
    base = ck("pkg.m.Iface", t=ChunkType.CLASS)
    base_m = ck("pkg.m.Iface.save", t=ChunkType.METHOD, parent="pkg.m.Iface", exported=True,
                doc="Persist the session to the response.")
    sub = ck("pkg.m.Impl", t=ChunkType.CLASS, bases=["Iface"], doc="An implementation here.")
    sub_m = ck("pkg.m.Impl.save", t=ChunkType.METHOD, parent="pkg.m.Impl", exported=True)
    assert UndocumentedDetector().detect(ctx(base, base_m, sub, sub_m)) == []


# ── unused_import ──
def _module(file, code):
    return ck(file.replace("/", ".").removesuffix(".py"), t=ChunkType.MODULE, file=file,
              code=code)


def test_unused_import_judged_per_file_not_per_function():
    mod = _module("pkg/conf.py", "import json\nimport os\nfrom __future__ import annotations\n")
    fn = ck("pkg.conf.load", file="pkg/conf.py", code="def load(p):\n    return json.load(p)")
    gaps = UnusedImportDetector().detect(ctx(mod, fn))
    assert [g.title for g in gaps] == ["`pkg/conf.py` imports `os` but never uses it"]


def test_unused_import_skips_init_and_explicit_reexport():
    init = _module("pkg/__init__.py", "from .app import Flask\n")
    reexp = _module("pkg/api.py", "from .app import Flask as Flask\n")
    assert UnusedImportDetector().detect(ctx(init, reexp)) == []


# ── always_passing_test ──
def test_always_passing_ignores_fixtures_and_helper_asserts():
    fixture = ck("tests.conftest.app", t=ChunkType.TEST, file="tests/conftest.py",
                 code="def app():\n    return Flask()")
    helper = ck("tests.test_c.common_check", t=ChunkType.TEST, file="tests/test_c.py",
                code="def common_check(app):\n    assert app.config['X']")
    test = ck("tests.test_c.test_from_file", t=ChunkType.TEST, file="tests/test_c.py",
              code="def test_from_file():\n    app = make()\n    common_check(app)")
    assert AlwaysPassingTestDetector().detect(ctx(fixture, helper, test)) == []


def test_always_passing_still_flags_assertless_test():
    t = ck("tests.test_x.test_nothing", t=ChunkType.TEST, file="tests/test_x.py",
           code="def test_nothing():\n    make()")
    assert len(AlwaysPassingTestDetector().detect(ctx(t))) == 1


# ── docstring_drift ──
def test_docstring_drift_ignores_prose_lines_with_colons():
    doc = ("Run the server.\n\n    The development server is not for production:\n"
           "    If this: then that\n\n    :param host: the host\n")
    c = ck("pkg.m.run", doc=doc, sig="def run(self, host=None)")
    assert DocstringDriftDetector().detect(ctx(c)) == []


def test_docstring_drift_allows_kwargs_forwarding():
    doc = "Register.\n\n:param url_prefix: prefix\n:param subdomain: sub\n"
    c = ck("pkg.m.register", doc=doc, sig="def register(self, bp, **options)")
    assert DocstringDriftDetector().detect(ctx(c)) == []


def test_docstring_drift_google_section_still_caught():
    doc = "Fetch.\n\n    Args:\n        token: the token\n        ttl: seconds\n"
    c = ck("pkg.m.fetch", doc=doc, sig="def fetch(token)")
    gaps = DocstringDriftDetector().detect(ctx(c))
    assert gaps and "ttl" in gaps[0].title


# ── contract_drift ──
def _pair(base_sig, sub_sig, name="dispatch"):
    return (ck("pkg.m.Base", t=ChunkType.CLASS), ck("pkg.m.Sub", t=ChunkType.CLASS, bases=["Base"]),
            ck(f"pkg.m.Base.{name}", t=ChunkType.METHOD, parent="pkg.m.Base", sig=base_sig),
            ck(f"pkg.m.Sub.{name}", t=ChunkType.METHOD, parent="pkg.m.Sub", sig=sub_sig))


def test_contract_drift_skips_init_and_compatible_widening():
    assert ContractDriftDetector().detect(ctx(*_pair("def __init__(self, a)",
                                                     "def __init__(self, a, b, c)", "__init__"))) == []
    assert ContractDriftDetector().detect(ctx(*_pair("def dispatch(self)",
                                                     "def dispatch(self, **kw)"))) == []
    assert ContractDriftDetector().detect(ctx(*_pair("def dispatch(self, a)",
                                                     "def dispatch(self, a, b=1)"))) == []


def test_contract_drift_flags_new_required_param_with_generic_annotations():
    gaps = ContractDriftDetector().detect(ctx(*_pair(
        "def dispatch(self, a: dict[str, int])", "def dispatch(self, a: dict[str, int], b)")))
    assert len(gaps) == 1


# ── test_code_drift ──
def test_test_code_drift_resolves_reexports_assignments_and_subpackages():
    init = ck("flask.__init__", t=ChunkType.MODULE, file="flask/__init__.py",
              code="from .signals import appcontext_popped\nfrom . import json\n")
    glob = ck("flask.globals", t=ChunkType.MODULE, file="flask/globals.py",
              code="_cv_app = ContextVar('x')\n")
    jmod = ck("flask.json.__init__", t=ChunkType.MODULE, file="flask/json/__init__.py",
              code="import json as _json\n")
    t = ck("tests.test_t.test_x", t=ChunkType.TEST, file="tests/test_t.py",
           imports=["from flask import appcontext_popped", "from flask.globals import _cv_app",
                    "from flask import json"])
    assert TestCodeDriftDetector().detect(ctx(init, glob, jmod, t)) == []


def test_test_code_drift_reports_once_per_file():
    mod = ck("app.auth", t=ChunkType.MODULE, file="app/auth.py", code="x = 1\n")
    tests = [ck(f"tests.test_a.test_{i}", t=ChunkType.TEST, file="tests/test_a.py",
                imports=["from app.auth import gone"]) for i in range(3)]
    assert len(TestCodeDriftDetector().detect(ctx(mod, *tests))) == 1


# ── security / env ──
def test_security_skips_reraising_bare_except_and_hmac_sha1():
    reraise = ck("pkg.m.wsgi", code="def wsgi():\n    try:\n        go()\n    except:\n"
                                    "        err = 1\n        raise\n")
    hmac_sha1 = ck("pkg.m.sig", code="def sig():\n    return hmac.new(k, m, hashlib.sha1())")
    assert SecurityPatternDetector().detect(ctx(reraise, hmac_sha1)) == []


def test_security_still_flags_swallowing_bare_except():
    swallow = ck("pkg.m.f", code="def f():\n    try:\n        go()\n    except:\n        pass\n")
    assert len(SecurityPatternDetector().detect(ctx(swallow))) == 1


def test_env_var_documented_in_rst_or_set_internally_not_flagged():
    doc = ck("docs/config.rst#debug", t=ChunkType.DOC, file="docs/config.rst",
             code="Set ``FLASK_DEBUG`` to enable.", lang=Language.MARKDOWN)
    use = ck("pkg.m.dbg", code="def dbg():\n    return os.getenv('FLASK_DEBUG')")
    internal = ck("pkg.m.run", code="def run():\n    os.environ['FROM_CLI'] = '1'\n"
                                    "    return os.getenv('FROM_CLI') or os.getenv('PYTHONSTARTUP')")
    assert EnvVarUndocumentedDetector().detect(ctx(doc, use, internal)) == []


# ── runner gating ──
def test_experimental_detectors_off_by_default(monkeypatch):
    monkeypatch.delenv("GAP_EXPERIMENTAL_DETECTORS", raising=False)
    names = {d.name for d in default_detectors()}
    assert "optimization.nplus1_query" not in names and "coverage.untested" in names
    monkeypatch.setenv("GAP_EXPERIMENTAL_DETECTORS", "1")
    assert "optimization.nplus1_query" in {d.name for d in default_detectors()}


def test_staleness_skipped_on_shallow_history():
    a = ck("pkg.a.f", file="pkg/a.py", churn=1)
    gaps = run_detectors("r", [a])
    assert not any(g.family.value == "staleness" for g in gaps)
