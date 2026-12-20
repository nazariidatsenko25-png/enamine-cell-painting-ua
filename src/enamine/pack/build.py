"""Publish an allowlisted, traceable local submission."""

import html
import json
import re
import shutil
import subprocess
import tempfile
import tomllib
import zipfile
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .manifest import read_manifest, sha256, write_manifest
from .verify import BASE, FIGURES, require, table, verify, verify_delivery, verify_stage


def matches(actual, display, field):
    if not actual or not display:
        return False
    if actual == display:
        return True
    text = display.replace("−", "-").replace(",", ".").strip()
    value = text.removesuffix("%").strip()
    if not re.fullmatch(r"[+-]?\d+(\.\d+)?", value):
        return False
    try:
        number = Decimal(actual)
        if text.endswith("%") and field == "count_cv":
            number *= 100
        return number.quantize(Decimal(value)) == Decimal(value)
    except InvalidOperation:
        return False


def check_sources(run, source, allowed):
    claims = table(source)
    fields = json.loads(Path("contracts/io.json").read_text())["csv"][
        "delivery/slide_sources.csv"
    ]
    require(list(claims) == fields and len(claims) > 0, "Invalid slide_sources.csv")
    require(
        not claims.duplicated(
            ["slide", "claim_id", "artifact", "row_key", "field"]
        ).any(),
        "Duplicate claim",
    )
    data = {}
    for row in claims.itertuples():
        require(
            row.run_id == run.name and row.claim_id and row.slide.isdigit(),
            "Invalid claim or run_id",
        )
        if row.source_url:
            require(
                row.source_url.startswith(("https://", "http://")), "Invalid source URL"
            )
            if not row.artifact:
                require(
                    row.display_value and not row.row_key and not row.field,
                    "Invalid external annotation",
                )
                continue
        require(
            row.artifact in allowed and row.artifact.endswith(".csv"),
            f"Unexpected source: {row.artifact}",
        )
        if row.artifact not in data:
            data[row.artifact] = table(run / row.artifact)
        df = data[row.artifact]
        for part in re.split(r"[|;,]", row.row_key):
            key, sep, value = part.partition("=")
            require(sep and key in df and value, f"Invalid key: {part}")
            df = df[df[key] == value]
        require(len(df) == 1 and row.field in df, f"Unresolved: {row.claim_id}")
        require(
            matches(df.iloc[0][row.field], row.display_value, row.field),
            f"Value mismatch: {row.claim_id}",
        )
    return set(claims.slide)


def copy_file(source, dest):
    require(
        source.is_file() and not source.is_symlink(), f"Missing or linked: {source}"
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, dest)


def _bonus_methodology(files: set[str]) -> str:
    """Only a verified decision may ship the narrative of the reviewed run."""
    return (
        "bonus_methodology.md" if "bonus/decision.csv" in files else "bonus_protocol.md"
    )


def build(run_dir: Path, slides: Path, *, config=BASE) -> Path:
    dest = run_dir / "delivery"
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(dest)
    cfg = tomllib.loads(config.read_text())
    require(not cfg.get("synthetic", False), "Synthetic delivery prohibited")
    report = verify(run_dir, config=config)
    names = ["main", "analysis"]
    if (run_dir / "bonus").exists():
        names.append("bonus")
    warnings = []
    if report["bonus"] != "complete":
        warnings.append(
            "Bonus incomplete: confirm reference evidence and exclusions with P3"
        )
    try:
        verify_stage(run_dir / "demo", config=config)
        demo = "complete"
    except (ValueError, OSError, KeyError, TypeError) as exc:
        demo = "static"
        warnings.append(
            f"Demo unavailable ({type(exc).__name__}). Use analysis/figures/validation.png"
        )
    csvs = json.loads(Path("contracts/io.json").read_text())["csv"]
    files = {
        k
        for k in csvs
        if k.split("/")[0] in names
        and not k.endswith("/wells.csv")
        and (run_dir / k).is_file()
    }
    files.update(f"analysis/figures/{name}.png" for name in FIGURES)
    files.update(
        [
            "analysis/folds.json",
            "analysis/sensitivity_summary.json",
            "analysis/figures/captions.json",
        ]
    )
    for name in (
        "rms_ranges",
        "method_summary",
        "method_agreement",
        "density_correlations",
        "structures",
        "objects",
    ):
        path = f"analysis/{name}.csv"
        if (run_dir / path).is_file():
            files.add(path)
    if demo == "complete":
        files.add("demo/index.html")
    if "bonus" in names:
        files.update(
            f"bonus/{name}"
            for name in (
                "moa.md",
                "assessment.json",
                "extended_v4.json",
                "figures/x.png",
                "provenance.json",
                "sensitivity.csv",
            )
            if (run_dir / "bonus" / name).is_file()
        )
    source = slides / "slide_sources.csv"
    pages = check_sources(run_dir, source, files)
    try:
        with zipfile.ZipFile(slides / "enamine.pptx") as deck:
            count = sum(
                bool(re.fullmatch(r"ppt/slides/slide\d+\.xml", n))
                for n in deck.namelist()
            )
            require(deck.testzip() is None and 3 <= count <= 5, "Invalid PPTX")
    except zipfile.BadZipFile as exc:
        raise ValueError("Invalid PPTX") from exc
    require(pages == {str(i) for i in range(1, count + 1)}, "Missing slide sources")
    require((slides / "enamine.pdf").read_bytes().startswith(b"%PDF-"), "Invalid PDF")
    from ..frontend.slides import verify_slide_bundle

    verify_slide_bundle(run_dir, slides)
    upstream_names = names + (["demo"] if demo == "complete" else [])
    upstream = {n: sha256(run_dir / n / "manifest.json") for n in upstream_names}
    with tempfile.TemporaryDirectory(dir=run_dir) as tmp:
        out = Path(tmp) / "delivery"
        for name in sorted(files):
            copy_file(run_dir / name, out / name)
        if demo == "static":
            static = out / "demo/static.html"
            static.parent.mkdir()
            captions = json.loads(
                (run_dir / "analysis/figures/captions.json").read_text()
            )
            content = [
                "<!doctype html><html lang=uk><meta charset=utf-8>",
                "<title>4T1 — результати</title><h1>4T1 — результати</h1>",
                "<p>Інтерактивна демонстрація недоступна. Статичні результати.</p>",
                f"<p>{html.escape(warnings[-1])}</p>",
            ]
            for name in FIGURES:
                caption = (
                    captions.get(name, name) if isinstance(captions, dict) else name
                )
                if isinstance(caption, dict):
                    caption = " ".join(
                        str(caption.get(key, "")) for key in ("caption", "limitation")
                    )
                content.append(
                    f'<figure><img style="max-width:100%" src="../analysis/figures/{name}.png" alt="{name}"><figcaption>{html.escape(str(caption))}</figcaption></figure>'
                )
            static.write_text("\n".join(content), encoding="utf-8")
        for name in (
            "enamine.pptx",
            "enamine.pdf",
            "slide_claims.csv",
            "slide_manifest.json",
        ):
            copy_file(slides / name, out / "slides" / name)
        copy_file(source, out / "slide_sources.csv")
        copy_file(source, out / "slides/slide_sources.csv")
        for name in (
            "README.md",
            ".python-version",
            "pyproject.toml",
            "uv.lock",
            "data/README.md",
            "configs/analysis.toml",
            "configs/bonus.toml",
            "configs/frontend.toml",
            "configs/base.toml",
            "contracts/io.json",
            "contracts/snapshot.json",
            "contracts/main_map.csv",
            "contracts/main_features.csv",
            "contracts/bonus_map.csv",
            "contracts/bonus_features.csv",
            "docs/Enamine-unified.md",
            "docs/biology/biological_interpretation.md",
            "docs/biology/feature_guide.md",
            "docs/biology/scientific_sources.md",
            "docs/biology/bonus_protocol.md",
            "frontend/README.md",
            "frontend/package.json",
            "frontend/package-lock.json",
            "frontend/src/index.html",
            "frontend/src/app.css",
            "frontend/src/app.js",
            "frontend/scripts/slides.mjs",
            "frontend/scripts/pdf_text.swift",
            "slides/build.sh",
            "slides/export_pdf.sh",
            "references/compounds.csv",
            "references/coverage.json",
            "references/measurements.csv",
            "references/feature_map.csv",
            "references/plan.csv",
        ):
            copy_file(Path(name), out / name)
        methodology = _bonus_methodology(files)
        copy_file(
            Path("docs/biology") / methodology,
            out / "docs/biology/bonus_methodology.md",
        )
        if "bonus/decision.csv" in files:
            for name in (
                "docs/biology/bonus_x_report.md",
                "docs/biology/bonus_x_literature_review.md",
                "docs/biology/bonus_x_reference_audit.md",
                "docs/biology/bonus_x_extra_references.md",
                "docs/biology/bonus_x_independent_check.md",
                "references/reviewed.json",
                "references/decision.csv",
                "references/joint_review.csv",
                "docs/biology/moa.md",
            ):
                copy_file(Path(name), out / name)
            if Path("references/extended_v4.json").is_file():
                copy_file(
                    Path("references/extended_v4.json"),
                    out / "references/extended_v4.json",
                )
        for stage in upstream_names:
            copy_file(
                run_dir / stage / "manifest.json", out / "provenance" / f"{stage}.json"
            )
        for path in package_sources():
            copy_file(path, out / path)
        write_manifest(
            out,
            {
                "stage": "delivery",
                "run_id": run_dir.name,
                "synthetic": False,
                "core_status": "complete",
                "demo_status": demo,
                "bonus_status": report["bonus"],
                "input_sha256": {
                    n: read_manifest(run_dir / n / "manifest.json")["input_sha256"]
                    for n in names
                },
                "config_sha256": sha256(config),
                "upstream_sha256": upstream,
                "warnings": warnings,
            },
        )
        verify_delivery(out)
        out.rename(dest)
    return dest


def package_sources():
    # In a Git checkout require the exact reviewed source, including for new files.
    root = Path("src/enamine")
    if Path(".git").exists():
        tracked = subprocess.check_output(
            ["git", "ls-files", "-z", "--", "src/enamine"], text=True
        )
        paths = {Path(p) for p in tracked.split("\0") if p.endswith(".py")}
        require(paths <= set(root.rglob("*.py")), "Missing package sources")
    # An integration archive has no Git metadata. Restrict it to the plan's modules.
    allowed = {
        "__init__.py",
        "__main__.py",
        "bonus/__init__.py",
        "bonus/assessment.py",
        "bonus/compare.py",
        "bonus/decision.py",
        "bonus/effects.py",
        "bonus/fetch.py",
        "bonus/joint.py",
        "bonus/plots.py",
        "bonus/profile.py",
        "bonus/read.py",
        "bonus/references.py",
        "bonus/review.py",
        "bonus/sensitivity.py",
        "cli.py",
        "frontend/__init__.py",
        "frontend/build.py",
        "frontend/slides.py",
        "ingest/__init__.py",
        "ingest/read.py",
        "ingest/schema.py",
        "main/__init__.py",
        "main/effects.py",
        "main/overlap.py",
        "main/plots.py",
        "main/selection.py",
        "main/sensitivity.py",
        "main/summaries.py",
        "main/validation.py",
        "pack/__init__.py",
        "pack/build.py",
        "pack/manifest.py",
        "pack/verify.py",
        "warmup/__init__.py",
        "warmup/metrics.py",
        "warmup/select.py",
    }
    paths = sorted(root.rglob("*.py"))
    require(
        {p.relative_to(root).as_posix() for p in paths} == allowed,
        "Review new Python modules before packaging",
    )
    return paths
