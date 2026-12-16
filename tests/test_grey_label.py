"""The grey-label lock: no platform brand and no provider host ships.

This package is installed by integrators of different providers, and the
provider is named by the caller's `base_url` — never by us. A hostname or a
platform name that leaked into a docstring, a default argument or a
generated model would put somebody else's brand into every traceback and
every `help()` page of a provider who has nothing to do with them.

The test is a grep over the INSTALLED PACKAGE — `src/ringivo`, which is
exactly what `[tool.hatch.build.targets.wheel]` ships — rather than over the
repository. The vendored `spec/` directory is not packaged and so is not
scanned; `ringivo/_generated_types.py`, whose class names, field names and
`Literal` values are lifted from that spec, IS packaged and IS scanned,
which is the half that could regress without anybody editing a line by
hand.

The same scan holds the API's vendor rule: the SDK names no vendor the
platform is built on — only carriers may be named. The README, which PyPI shows to every integrator, is scanned too.

Cheap and durable on purpose: it costs milliseconds, it needs no network,
and it fails on the next `scripts/generate.sh` run that pulls a branded
string out of a spec.
"""

from __future__ import annotations

import codecs
import pkgutil
import re
from pathlib import Path
from types import ModuleType

import ringivo

# The names this package must never carry, kept rot13-encoded so this public
# repository does not itself spell them anywhere. The second group is the
# speech-to-text service and its model family: the API stopped naming them
# on 2026-10-01, and nothing here may name them either. The model family is
# matched at a word start only, so an ordinary word that contains it does
# not fail the test.
#
# The third group is the vendors the platform is built on (the API's vendor
# rule): the phone system and its device and media products, the rating
# engine, the speech, AI and email providers, the clouds, the edge, the error
# inbox, the identity check, the number-lookup and porting services. Carriers
# are allowed and are not here. The rule is the API's own check: a name counts
# on a word or camelCase boundary in any case, never run into other letters
# (so a carrier such as Inteliquent, or a schema named AddressEntry, passes),
# and an acronym counts only in capitals.
VENDOR_NAMES = [
    codecs.decode(name, "rot13")
    for name in (
        "argfncvraf",
        "arg-fncvraf",
        "fancfbyhgvba",
        "fanczbovyr",
        "fancohvyqre",
        "fanc.uq",
        "ptengrf",
        "yvirxvg",
        "bcranv",
        "naguebcvp",
        "pynhqr",
        "ryriraynof",
        "pybhqsyner",
        "pybhqsebag",
        "xnznvyvb",
        "serrfjvgpu",
        "egcratvar",
        "zrvyvfrnepu",
        "cbegpbageby",
        "cbegvat.pbz",
        "qvqvg",
        "gryvdhr",
        "fxlfjvgpu",
        "fragel",
        "cbfgznex",
        "benpyr",
        "nznmba",
        "nznmbanjf",
        "cynva.pbz",
    )
]
VENDOR_ACRONYMS = [
    codecs.decode(word, "rot13").upper() for word in ("aqc", "azf", "bpve", "bpv", "njf", "frf")
]
FORBIDDEN = re.compile(
    "|".join(
        [
            codecs.decode("gryanzvp|gryvzngvp", "rot13"),
            codecs.decode("qrrctenz", "rot13"),
            r"\b" + codecs.decode("abin", "rot13"),
            r"ringivo\.com",
            # The case-insensitive part is scoped to the name, so the boundaries stay
            # case-sensitive: a camelCase hump counts, a lowercase run-on does not.
            r"(?-i:(?:(?<![A-Za-z])|(?<=[a-z])(?=[A-Z])))(?:"
            + "|".join(re.escape(name) for name in VENDOR_NAMES)
            + r")(?-i:(?![a-z]))",
            r"(?<![A-Za-z])(?-i:" + "|".join(VENDOR_ACRONYMS) + r")(?![A-Za-z])",
        ]
    ),
    re.IGNORECASE,
)

README = Path(__file__).resolve().parent.parent / "README.md"

# Everything the wheel carries that a human or a tool can read.
SCANNED_SUFFIXES = {".py", ".pyi", ".txt", ".json", ".yaml", ".yml", ".md", ".cfg", ".typed"}


def _packaged_files() -> list[Path]:
    package = Path(ringivo.__file__).parent
    return sorted(
        path
        for path in package.rglob("*")
        if path.is_file()
        and "__pycache__" not in path.parts
        and (path.suffix in SCANNED_SUFFIXES or path.name == "py.typed")
    )


def test_no_packaged_file_names_a_platform_brand_or_a_provider_host() -> None:
    files = _packaged_files()

    # The DENOMINATOR, asserted first: "no matches" and "nothing searched"
    # must not look alike. A refactor that moved the package would otherwise
    # leave this test passing over an empty file list forever.
    #
    # It used to be a count — `> 100`, which was really a proxy for "the
    # vendored generated tree is still there". That tree is gone, and no
    # replacement count would be worth anything: this package is a dozen
    # hand-written modules, so any threshold low enough to pass is low
    # enough for a half-broken scan to pass too.
    #
    # So the denominator is CROSS-CHECKED instead of guessed, against a
    # second enumeration that shares no code with the first. `_packaged_files`
    # walks the filesystem with `rglob`; `pkgutil` asks the import system what
    # `ringivo` actually contains. A scan that quietly stopped finding files
    # would have to break both, the same way, to stay green.
    scanned = {path.name for path in files}
    modules = {f"{name}.py" for _, name, _ in pkgutil.iter_modules(ringivo.__path__)}

    # ANCHORS, so the cross-check cannot pass by finding nothing twice: two
    # empty sets satisfy `modules <= scanned` perfectly. These files are the
    # package — every one of them must be in the scan, named rather than
    # counted, and `_generated_types.py` is the machine-written half whose
    # identifiers come from the spec rather than from a person.
    anchors = {
        "__init__.py",
        "_generated_types.py",
        "async_client.py",
        "async_fax_accounts.py",
        "async_faxes.py",
        "async_webhook_deliveries.py",
        "async_webhook_endpoints.py",
        "client.py",
        "fax_accounts.py",
        "faxes.py",
        "models.py",
        "py.typed",
        "webhook_deliveries.py",
        "webhook_endpoints.py",
        "webhooks.py",
    }
    assert anchors <= scanned, (
        f"the scan searched {len(files)} files and missed {sorted(anchors - scanned)} — "
        "it is broken, and a clean result from it means nothing"
    )
    # And every module the import system knows about, so a file added later
    # is covered without anybody remembering to add it above.
    assert modules <= scanned, (
        f"the scan searched {len(files)} files and missed {sorted(modules - scanned)} — "
        "it is broken, and a clean result from it means nothing"
    )

    offenders = {
        str(path): sorted({match.group(0).lower() for match in FORBIDDEN.finditer(text)})
        for path in files
        if (text := path.read_text(encoding="utf-8", errors="replace")) and FORBIDDEN.search(text)
    }

    assert offenders == {}, (
        f"{len(offenders)} of {len(files)} packaged files name a forbidden brand or host: "
        f"{offenders}"
    )


def test_the_forbidden_pattern_fires_on_the_speech_to_text_names() -> None:
    # The control for the scan above: a pattern that matched nothing would
    # make that scan pass in silence.
    service = codecs.decode("Qrrctenz", "rot13")
    model = codecs.decode("abin-3", "rot13")
    assert FORBIDDEN.search(f"made by {service}")
    assert FORBIDDEN.search(f"model: {model}")
    assert not FORBIDDEN.search("an innovation in transcripts")


def test_the_readme_names_no_vendor() -> None:
    # PyPI shows the README to every integrator, so it is SDK surface too.
    text = README.read_text(encoding="utf-8")
    assert len(text) > 1000, "the README read as almost empty — the scan is not reading it"
    found = sorted({match.group(0).lower() for match in FORBIDDEN.finditer(text)})
    assert found == [], f"the README names a forbidden brand, host or vendor: {found}"


def test_the_forbidden_pattern_fires_on_the_vendor_names_and_passes_carriers() -> None:
    # The control for the vendor half of both scans.
    assert FORBIDDEN.search(codecs.decode("argfncvraf", "rot13") + "Number")
    assert FORBIDDEN.search("the " + codecs.decode("aqc", "rot13").upper() + " login")
    assert FORBIDDEN.search(codecs.decode("njf", "rot13").upper() + "_REGION")
    assert FORBIDDEN.search(codecs.decode("pybhqsyner", "rot13").upper() + " token")
    assert FORBIDDEN.search(codecs.decode("fanc", "rot13").upper() + ".HD")
    assert FORBIDDEN.search("is" + codecs.decode("argfncvraf", "rot13").capitalize() + "Enabled")
    assert not FORBIDDEN.search(
        "Bandwidth, Sinch, Telnyx, Twilio and Inteliquent carry calls; uses a session, aws-free, "
        "AddressEntry, whoDidItems"
    )


def test_no_client_compiles_in_a_base_url_of_its_own() -> None:
    # The same rule from the API's side: there is no default to fall back
    # to, so a caller who forgets their provider's URL is told, not
    # silently pointed at somebody's server.
    #
    # EVERY client, found rather than listed. The file scan above catches a
    # brand or a known host wherever it appears, but a default argument
    # naming some other provider — `api.acme.example` — is forbidden by
    # this rule and by nothing else, so a client this test does not reach
    # is a client the rule does not cover.
    import inspect

    def takes_a_base_url(exported: object) -> bool:
        if not inspect.isclass(exported):
            return False
        try:
            return "base_url" in inspect.signature(exported).parameters
        except (TypeError, ValueError):
            # `inspect.signature` refuses a bare Exception subclass, and
            # most of what else this package exports is one.
            return False

    clients = {
        name: exported
        for name in ringivo.__all__
        if takes_a_base_url(exported := getattr(ringivo, name))
    }

    # The DENOMINATOR: "no client defaults its base_url" and "no client was
    # searched" must not look alike.
    assert len(clients) >= 2, f"only {sorted(clients)} was searched — the sweep is broken"

    for name, client in clients.items():
        parameter = inspect.signature(client).parameters["base_url"]
        assert parameter.default is inspect.Parameter.empty, f"{name} defaults its base_url"


# -- The source distribution ---------------------------------------------------
# The sdist carries every file the repository does (pyproject.toml lists no
# sdist subset): the vendored spec, the tests and the scripts too. The wheel
# scan above does not read them, so this one does, for the platform's own name
# only (the vendored spec names carriers and standards, which are fine).
ROOT = Path(__file__).resolve().parent.parent
BRAND = re.compile(codecs.decode("gryanzvp|gryvzngvp", "rot13"), re.IGNORECASE)
NOT_SHIPPED = {
    ".git",
    ".venv",
    "venv",
    "dist",
    "build",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    ".uv",
}


def _source_files() -> list[Path]:
    return sorted(
        path
        for path in ROOT.rglob("*")
        if path.is_file() and not NOT_SHIPPED.intersection(path.relative_to(ROOT).parts)
    )


def test_no_file_of_the_source_distribution_names_the_platform() -> None:
    files = _source_files()

    # The DENOMINATOR, named rather than counted: the files most likely to
    # carry the name, the vendored description first.
    scanned = {path.relative_to(ROOT).as_posix() for path in files}
    anchors = {
        "spec/openapi.yaml",
        "README.md",
        "CHANGELOG.md",
        "pyproject.toml",
        "scripts/generate.sh",
        "scripts/neutralize_spec.py",
        "tests/test_pbx.py",
    }
    assert anchors <= scanned, f"the scan of {len(files)} files missed {sorted(anchors - scanned)}"

    offenders = {
        path.relative_to(ROOT).as_posix(): len(BRAND.findall(text))
        for path in files
        if BRAND.search(text := path.read_text(encoding="utf-8", errors="replace"))
    }

    assert offenders == {}, (
        f"{len(offenders)} of {len(files)} files name the platform (run scripts/generate.sh, "
        f"which neutralizes the vendored spec, or reword the file): {offenders}"
    )


def _neutralizer() -> ModuleType:
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "neutralize_spec", ROOT / "scripts" / "neutralize_spec.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_spec_neutralizer_takes_every_spelling_out_and_keeps_the_sense() -> None:
    name = codecs.decode("Gryvzngvp", "rot13")
    text = (
        f"connected to {name} over SIP. {name} support can revoke it.\n"
        f"calls go to the {name} emergency carrier.\n"
        f"territory: {name.lower()}\n"
        f"A name starting\n  `X-{name}` (any case) is refused; a token may not name `X-{name}-*`.\n"
        f"a pattern starting `X-{name.upper()}` is refused\n"
    )

    assert BRAND.search(text), "the pattern must match the name before the rewrite"
    once = _neutralizer().neutralize(text)

    assert not BRAND.search(once), once
    assert "connected to the platform over SIP" in once
    assert "calls go to the platform emergency carrier." in once
    assert "your provider's support can revoke" in once
    assert "territory: platform" in once
    assert "A name starting\n  with your provider's reserved prefix (any case)" in once
    assert "may not name a header with that prefix." in once
    assert "starting with your provider's reserved prefix is refused" in once
    # Running it again (every spec sync does) changes nothing.
    assert _neutralizer().neutralize(once) == once
