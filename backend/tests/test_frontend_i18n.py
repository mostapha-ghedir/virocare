"""Static consistency checks between the frontend and the backend (no browser needed)."""
import json
import re
from pathlib import Path

import pytest

from backend.models.enums import AppointmentStatus, LabRequestStatus, Role

ROOT = Path(__file__).resolve().parents[2]
FRONT = ROOT / "frontend"
LANGS = ["fr", "ar", "en"]


def flatten(tree, prefix=""):
    out = {}
    for k, v in tree.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            out.update(flatten(v, key + "."))
        else:
            out[key] = v
    return out


@pytest.fixture(scope="module")
def locales():
    return {lang: flatten(json.loads((FRONT / "locales" / f"{lang}.json").read_text(encoding="utf-8"))) for lang in LANGS}


def test_all_languages_have_identical_keys(locales):
    base = set(locales["en"])
    for lang in LANGS:
        assert set(locales[lang]) == base, f"{lang}: missing {base - set(locales[lang])}, extra {set(locales[lang]) - base}"


def test_no_empty_translations_and_placeholders_match(locales):
    for key, en in locales["en"].items():
        for lang in LANGS:
            value = locales[lang][key]
            assert isinstance(value, str) and value.strip(), f"{lang}:{key} is empty"
            assert set(re.findall(r"\{(\w+)\}", value)) == set(re.findall(r"\{(\w+)\}", en)), f"{lang}:{key} placeholders differ"


def test_arabic_is_actually_arabic(locales):
    # Guards against pasting French/English into ar.json (technical tokens such as HIV/CD4 are allowed).
    latin_only = [k for k, v in locales["ar"].items()
                  if not re.search(r"[\u0600-\u06FF]", v) and not re.fullmatch(r"[A-Z0-9 ]+", v)      # pure acronyms (HIV, CD4) are fine
                  and k != "common.code" and not k.startswith("units.")]
    assert latin_only == []


def _backend_codes():
    codes = set()
    pattern = re.compile(r'(?:Conflict|BadRequest|Forbidden|NotFound|Unauthorized|AppError)\(\s*"([a-z_]+)"')
    for path in (ROOT / "backend").rglob("*.py"):
        if "tests" not in path.parts:
            codes |= set(pattern.findall(path.read_text(encoding="utf-8")))
    # codes produced by the centralized exception handlers
    codes |= {"validation_error", "rate_limited", "internal_error", "unauthorized", "forbidden", "not_found",
              "method_not_allowed", "http_error"}
    return codes


def test_every_backend_error_code_is_translated(locales):
    missing = [c for c in sorted(_backend_codes()) if f"errors.{c}" not in locales["en"]]
    assert missing == []
    assert "errors.network_error" in locales["en"] and "errors.generic" in locales["en"]


def test_every_notification_key_is_translated(locales):
    keys = set()
    for path in (ROOT / "backend").rglob("*.py"):
        if "tests" not in path.parts:
            keys |= set(re.findall(r'"(notif_[a-z_]+)"', path.read_text(encoding="utf-8")))
    keys -= {"notif_appointment_"}               # prefix of a computed key (see below)
    keys |= {"notif_appointment_finalized", "notif_appointment_confirmed"}
    assert [k for k in sorted(keys) if f"notifications.{k}" not in locales["en"]] == []


def test_enum_values_have_labels(locales):
    for e in LabRequestStatus:
        assert f"status.request.{e.value}" in locales["en"]
    for e in AppointmentStatus:
        assert f"status.appointment.{e.value}" in locales["en"]
    for e in Role:
        assert f"roles.{e.value}" in locales["en"]
    for t in ("hiv_viral_load", "cd4", "hbv_dna", "hcv_rna", "full_panel"):
        assert f"test_types.{t}" in locales["en"]


def test_validation_messages_from_backend_validators_are_translated(locales):
    source = "".join((ROOT / f"backend/{f}").read_text() for f in ("utils/validators.py", "schemas/laboratory.py", "schemas/education.py", "schemas/communication.py", "schemas/appointment.py"))
    for code in set(re.findall(r'ValueError\("([a-z_]+)"\)', source)):
        assert f"validation.{code}" in locales["en"], code


FRONT_FILES = [p for p in FRONT.rglob("*") if p.suffix in {".js", ".html"} and "vendor" not in p.parts]
KEY = r"([a-z_]+(?:\.[a-z_0-9]+)+)"
KEY_PATTERNS = [
    re.compile(r"""\bt\(\s*['"]""" + KEY + r"""['"]"""),
    re.compile(r"""data-i18n[\w-]*=["']""" + KEY + r"""["']"""),
    re.compile(r"""\bi18n\w*\s*:\s*['"]""" + KEY + r"""['"]"""),
    re.compile(r"""\b(?:btn|badge)\(\s*['"]""" + KEY + r"""['"]"""),
    re.compile(r"""\b(?:labelKey|messageKey|titleKey|confirmKey|emptyKey|hintKey|placeholderKey|successKey|submitKey|valueKey)\s*[:=]\s*['"]""" + KEY + r"""['"]"""),
]


def test_every_literal_i18n_key_used_in_frontend_exists(locales):
    used = {}
    for path in FRONT_FILES:
        text = path.read_text(encoding="utf-8")
        for pattern in KEY_PATTERNS:
            for key in pattern.findall(text):
                used.setdefault(key, path.name)
    missing = {k: f for k, f in used.items() if k not in locales["en"]}
    assert missing == {}
    assert used, "scanner found no keys at all (pattern broken?)"


def test_no_dangerous_dom_apis_in_frontend_js():
    banned = [r"\.innerHTML\s*[+]?=", r"\binsertAdjacentHTML\b", r"\bdocument\.write\b", r"\beval\(", r"new Function\("]
    for path in (FRONT / "js").glob("*.js"):
        text = path.read_text(encoding="utf-8")
        for pattern in banned:
            assert not re.search(pattern, text), f"{path.name} uses {pattern}"


def test_browser_storage_policy():
    """Token only in sessionStorage; localStorage only for the language preference."""
    for path in (FRONT / "js").glob("*.js"):
        text = path.read_text(encoding="utf-8")
        for use in re.findall(r"localStorage\.\w+\(([^)]*)\)", text):
            assert "STORAGE_KEY" in use, f"{path.name}: localStorage used for {use}"
    assert "sessionStorage" in (FRONT / "js/api.js").read_text()
    assert "localStorage" not in (FRONT / "js/api.js").read_text()


def test_vendor_libraries_are_local():
    assert (FRONT / "vendor/chart.umd.js").stat().st_size > 100_000
    assert (FRONT / "vendor/lucide.min.js").stat().st_size > 100_000
    for path in FRONT_FILES:
        if path.suffix == ".html":
            assert not re.search(r'<script[^>]+src="https?://', path.read_text(encoding="utf-8")), path.name


def test_html_pages_respect_the_content_security_policy():
    """CSP is script-src/style-src 'self': inline scripts, inline styles and on* handlers would be blocked in the browser."""
    pages = [p for p in FRONT.rglob("*.html") if "vendor" not in p.parts]
    assert len(pages) >= 4
    for path in pages:
        text = path.read_text(encoding="utf-8")
        assert "script-src 'self'" in text and "style-src 'self'" in text, f"{path.name}: missing CSP"
        assert not re.search(r'\sstyle="', text), f"{path.name}: inline style attribute"
        assert not re.search(r'\son[a-z]+="', text), f"{path.name}: inline event handler"
        assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", text), f"{path.name}: inline <script>"
        assert 'class="skip-link"' in text or path.parent.name == "dev", f"{path.name}: no skip link"


def test_every_lucide_icon_used_exists_in_the_vendored_build():
    vendor = (FRONT / "vendor/lucide.min.js").read_text(encoding="utf-8")
    pascal = lambda name: "".join(part.capitalize() for part in name.split("-"))   # noqa: E731
    used = {}
    for path in FRONT_FILES:
        text = path.read_text(encoding="utf-8")
        for name in re.findall(r"""data-lucide=["']([a-z0-9-]+)["']""", text) + re.findall(r"""\bicon\(\s*['"]([a-z0-9-]+)['"]""", text) \
                + re.findall(r"""\b(?:iconName|icon)\s*:\s*['"]([a-z0-9-]+)['"]""", text):
            used.setdefault(name, path.name)
    assert len(used) > 10
    missing = {n: f for n, f in used.items() if not re.search(rf"\b{pascal(n)}\b", vendor)}
    assert missing == {}
