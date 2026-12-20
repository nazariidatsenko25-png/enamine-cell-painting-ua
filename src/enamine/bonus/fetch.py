"""Enamine bonus · fetch. Small local extracts of the public reference plates.

This is the only bonus module that touches the network, and it never sends
anything: it downloads public files and keeps, per plate, only the wells of the
chosen reference compounds and of that plate's own DMSO, with the seven
comparable measurements. Extracts land in ``references/cache/`` (ignored by
Git). Everything after this step runs offline from those extracts.

    uv run --locked --with duckdb python -m enamine.bonus.fetch

``duckdb`` is needed only for JUMP cell counts; without it the JUMP count
column stays empty and the corresponding signs are reported as unavailable.
"""

from __future__ import annotations

import io
import logging
import urllib.error
import urllib.request
from pathlib import Path

import pandas as pd

from .references import DEFAULT_FOLDER, DOSE_SEPARATOR

LOG = logging.getLogger(__name__)

LINCS_REPO = (
    "https://raw.githubusercontent.com/broadinstitute/lincs-cell-painting/"
    "061870127481dcd73c29df85ebcfddeac2ed0828"
)
JUMP_REPO = (
    "https://raw.githubusercontent.com/jump-cellpainting/datasets/"
    "016e865fa0691244e0860943e41c7d6a88ed2580/metadata"
)
GALLERY = "https://cellpainting-gallery.s3.amazonaws.com"
JUMP_BUCKET = "cellpainting-gallery/cpg0016-jump"
JUMP_COUNTS = (
    f"{GALLERY}/cpg0016-jump/source_all/workspace/publication_data/"
    "2025_Chandrasekaran/jump_production_datastore/interim/"
    "jump_metadata_augmented.duckdb"
)
JUMP_DMSO = "JCP2022_033924"
LINCS_BATCH2_PLATEMAP_SUFFIX = "_A549_48H"
BROAD_ID_LENGTH = 13
DOSE_TOLERANCE = 0.05
TIMEOUT = 120
KEY_COLUMNS = ("dataset", "slice", "plate_id", "well", "role", "ref_compound", "dose")
LINCS_COUNT = "cell_count"
JUMP_COUNT = "Metadata_Count_Cells"


def _get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=TIMEOUT) as response:
        return response.read()


def _profile_columns(measurements: pd.DataFrame, dataset: str, count: str) -> list[str]:
    rows = measurements[measurements["dataset"] == dataset]
    return [name for name in rows["ref_feature"] if name and name != count]


def _nearest_dose(value: float, doses: list[str]) -> str:
    for dose in doses:
        if abs(value - float(dose)) <= DOSE_TOLERANCE * float(dose):
            return dose
    return ""


def _lincs_plates(batch: str) -> pd.DataFrame:
    url = f"{LINCS_REPO}/metadata/platemaps/{batch}/barcode_platemap.csv"
    plates = pd.read_csv(io.BytesIO(_get(url)), dtype=str)
    if "batch1" not in batch:
        keep = plates["Plate_Map_Name"].str.endswith(LINCS_BATCH2_PLATEMAP_SUFFIX)
        plates = plates[keep]
    return plates[["Assay_Plate_Barcode", "Plate_Map_Name"]]


def _lincs_extract(
    batch: str, plate: str, chosen: pd.DataFrame, features: list[str]
) -> pd.DataFrame | None:
    """Wells of the chosen compounds and of DMSO on one LINCS plate."""
    url = f"{GALLERY}/cpg0004-lincs/broad/workspace/profiles/{batch}/{plate}/{plate}_augmented.csv.gz"
    meta = ["Metadata_Well", "Metadata_broad_sample", "Metadata_mmoles_per_liter"]
    try:
        raw = pd.read_csv(
            io.BytesIO(_get(url)), compression="gzip", usecols=meta + features
        )
    except urllib.error.HTTPError as error:
        LOG.warning("LINCS %s %s: no profile (%s)", batch, plate, error.code)
        return None
    ids = {row["compound_id"][:BROAD_ID_LENGTH]: row for _, row in chosen.iterrows()}
    sample = raw["Metadata_broad_sample"].fillna("")
    is_dmso = sample == "DMSO"
    is_ref = sample.str[:BROAD_ID_LENGTH].isin(ids)
    if not is_ref.any():
        return None
    part = raw[is_dmso | is_ref].copy()
    rows = []
    for _, well in part.iterrows():
        entry = ids.get(str(well["Metadata_broad_sample"])[:BROAD_ID_LENGTH])
        dose = ""
        if entry is not None:
            dose = _nearest_dose(
                float(well["Metadata_mmoles_per_liter"]),
                entry["doses"].split(DOSE_SEPARATOR),
            )
        rows.append(
            {
                "dataset": "LINCS",
                "slice": batch,
                "plate_id": plate,
                "well": well["Metadata_Well"],
                "role": "dmso" if entry is None else "treated",
                "ref_compound": "" if entry is None else entry["ref_compound"],
                "dose": dose,
                **{name: well[name] for name in features},
            }
        )
    extract = pd.DataFrame.from_records(rows)
    count_url = (
        f"{LINCS_REPO}/profiles/cell_count/{batch}/{plate}/{plate}_cell_count.csv"
    )
    try:
        counts = pd.read_csv(io.BytesIO(_get(count_url)))
        well_column = next(
            name for name in counts.columns if name.endswith("Metadata_Well")
        )
        lookup = counts.set_index(well_column)[LINCS_COUNT]
        extract = extract.assign(**{LINCS_COUNT: extract["well"].map(lookup)})
    except (urllib.error.HTTPError, StopIteration, KeyError) as error:
        LOG.warning("LINCS %s: no cell count (%s)", plate, error)
        extract = extract.assign(**{LINCS_COUNT: pd.NA})
    return extract


def fetch_lincs(
    compounds: pd.DataFrame, measurements: pd.DataFrame, cache: Path
) -> int:
    features = _profile_columns(measurements, "LINCS", LINCS_COUNT)
    chosen = compounds[compounds["dataset"] == "LINCS"]
    written = 0
    for batch, group in chosen.groupby("slice"):
        for plate in _lincs_plates(batch)["Assay_Plate_Barcode"]:
            target = cache / "LINCS" / f"{plate}.csv"
            if target.is_file():
                written += 1
                continue
            extract = _lincs_extract(batch, plate, group, features)
            if extract is None:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            extract.to_csv(target, index=False, lineterminator="\n")
            written += 1
            LOG.info("LINCS %s: %d wells", plate, len(extract))
    return written


def _jump_layout() -> pd.DataFrame:
    wells = pd.read_csv(
        io.BytesIO(_get(f"{JUMP_REPO}/well.csv.gz")), compression="gzip"
    )
    plates = pd.read_csv(
        io.BytesIO(_get(f"{JUMP_REPO}/plate.csv.gz")), compression="gzip"
    )
    return wells.merge(plates, on=["Metadata_Source", "Metadata_Plate"], how="left")


def _jump_counts(plates: list[str]) -> pd.DataFrame | None:
    try:
        import duckdb
    except ImportError:
        LOG.warning("duckdb unavailable: JUMP cell counts skipped")
        return None
    connection = duckdb.connect()
    connection.execute("INSTALL httpfs; LOAD httpfs;")
    connection.execute(f"ATTACH '{JUMP_COUNTS}' AS meta (READ_ONLY)")
    marks = ",".join("?" for _ in plates)
    return connection.execute(
        f"SELECT Metadata_Plate, Metadata_Well, {JUMP_COUNT} FROM meta.cell_counts "
        f"WHERE Metadata_Plate IN ({marks})",
        plates,
    ).df()


def _jump_extract(
    plate: pd.Series, wells: pd.DataFrame, entry: pd.Series, features: list[str]
) -> pd.DataFrame:
    import pyarrow.fs
    import pyarrow.parquet

    source, batch, name = (
        plate["Metadata_Source"],
        plate["Metadata_Batch"],
        plate["Metadata_Plate"],
    )
    filesystem = pyarrow.fs.S3FileSystem(anonymous=True, region="us-east-1")
    path = f"{JUMP_BUCKET}/{source}/workspace/profiles/{batch}/{name}/{name}.parquet"
    table = pyarrow.parquet.read_table(
        path, columns=["Metadata_Well", *features], filesystem=filesystem
    ).to_pandas()
    roles = wells.set_index("Metadata_Well")["Metadata_JCP2022"]
    jcp = table["Metadata_Well"].map(roles)
    keep = jcp.isin([JUMP_DMSO, entry["compound_id"]])
    part = table[keep]
    treated = jcp[keep] == entry["compound_id"]
    return pd.DataFrame(
        {
            "dataset": "JUMP",
            "slice": entry["slice"],
            "plate_id": name,
            "well": part["Metadata_Well"].to_numpy(),
            "role": treated.map({True: "treated", False: "dmso"}).to_numpy(),
            "ref_compound": treated.map(
                {True: entry["ref_compound"], False: ""}
            ).to_numpy(),
            "dose": treated.map({True: entry["doses"], False: ""}).to_numpy(),
            **{name_: part[name_].to_numpy() for name_ in features},
        }
    )


def fetch_jump(compounds: pd.DataFrame, measurements: pd.DataFrame, cache: Path) -> int:
    features = _profile_columns(measurements, "JUMP", JUMP_COUNT)
    layout = _jump_layout()
    extracts: list[tuple[Path, pd.DataFrame]] = []
    for _, entry in compounds[compounds["dataset"] == "JUMP"].iterrows():
        source, _, plate_type = entry["slice"].partition(" ")
        hits = layout[
            (layout["Metadata_Source"] == source)
            & (layout["Metadata_JCP2022"] == entry["compound_id"])
            & (layout["Metadata_PlateType"] == (plate_type or "COMPOUND"))
        ]
        for _, plate in hits.drop_duplicates("Metadata_Plate").iterrows():
            name = plate["Metadata_Plate"]
            target = cache / "JUMP" / f"{name}__{entry['ref_compound']}.csv"
            if target.is_file():
                continue
            wells = layout[
                (layout["Metadata_Source"] == source)
                & (layout["Metadata_Plate"] == name)
            ]
            try:
                extracts.append((target, _jump_extract(plate, wells, entry, features)))
                LOG.info("JUMP %s %s", name, entry["ref_compound"])
            except (OSError, KeyError) as error:
                LOG.warning("JUMP %s %s: %s", name, entry["ref_compound"], error)
    if not extracts:
        return 0
    counts = _jump_counts(sorted({frame["plate_id"].iloc[0] for _, frame in extracts}))
    for target, frame in extracts:
        value = pd.Series(pd.NA, index=frame.index, dtype="object")
        if counts is not None:
            plate_counts = counts[counts["Metadata_Plate"] == frame["plate_id"].iloc[0]]
            value = frame["well"].map(
                plate_counts.set_index("Metadata_Well")[JUMP_COUNT]
            )
        target.parent.mkdir(parents=True, exist_ok=True)
        frame.assign(**{JUMP_COUNT: value}).to_csv(
            target, index=False, lineterminator="\n"
        )
    return len(extracts)


def fetch(folder: Path = DEFAULT_FOLDER) -> Path:
    """Fill ``references/cache/`` with one extract per reference plate."""
    compounds = pd.read_csv(folder / "compounds.csv", dtype=str, keep_default_na=False)
    measurements = pd.read_csv(
        folder / "measurements.csv", dtype=str, keep_default_na=False
    )
    cache = folder / "cache"
    LOG.info("LINCS extracts: %d", fetch_lincs(compounds, measurements, cache))
    LOG.info(
        "JUMP extracts written now: %d", fetch_jump(compounds, measurements, cache)
    )
    return cache


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    fetch()
