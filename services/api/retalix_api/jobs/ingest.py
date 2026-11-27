"""Data ingestion: raw Retalix CSVs -> validated -> Supabase Storage (raw files) + PostgreSQL (summaries).

Raw weekly rows (~6M) are not loaded into a frontend-queried table. Each product-edition becomes one row with its
weekly actuals / forecast / price packed into arrays, which is all the UI needs to draw sales-vs-forecast charts.

Validation reuses `product_discontinuation.data` (schema, integrity, censored-edition detection). Edition 94's
labels are stored as NULL because its outcome is not yet known.

Usage:
    python -m retalix_api.jobs.ingest                     # repository raw data
    python -m retalix_api.jobs.ingest --upload            # also upload raw files to Supabase Storage
"""
from __future__ import annotations

import io
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import Connection, text

from product_discontinuation import config
from product_discontinuation.data import (
    find_incomplete_editions,
    load_catalogue,
    load_product_details,
    merge_product_details,
    validate_catalogue,
    validate_product_details,
)
from product_discontinuation.persistence import to_jsonable
from retalix_ml.versioning import file_sha256

from ..core.config import get_settings
from ..database.session import get_engine
from .common import clean, copy_rows, setup

logger = logging.getLogger("retalix_api.jobs.ingest")
WEEKS = list(range(-config.MAX_WEEKS_OUT, 0))
RECORD_COLUMNS = ["edition_number", "product_key", "spring_summer", "discontinued", "first_week", "last_week",
                  "weeks_observed", "latest_status", "latest_price", "avg_price", "avg_actuals_per_week",
                  "avg_forecast_per_week", "total_actuals", "total_forecast", "weekly_actuals", "weekly_forecast",
                  "weekly_price"]


# ---------------------------------------------------------------------------------------------- transforms
def edition_rows(weekly: pd.DataFrame, censored: tuple[int, ...]) -> list[dict[str, Any]]:
    rows = []
    for edition, group in weekly.groupby("CatEdition"):
        seasons = group["SpringSummer"].unique()
        if len(seasons) != 1:
            raise ValueError(f"edition {edition} mixes seasons")
        is_censored = int(edition) in censored
        targets = group.drop_duplicates(config.GROUP_KEYS)[config.TARGET]
        rows.append({"edition_number": int(edition),
                     "season": "spring_summer" if bool(seasons[0]) else "autumn_winter",
                     "label_status": "censored" if is_censored else "final",
                     "first_week": int(group["WeeksOut"].min()), "last_week": int(group["WeeksOut"].max()),
                     "product_count": int(group["ProductKey"].nunique()),
                     "discontinued_count": None if is_censored else int(targets.astype(bool).sum()),
                     "weekly_rows": len(group)})
    return rows


def product_edition_rows(weekly: pd.DataFrame, censored: tuple[int, ...]) -> list[tuple]:
    """One tuple per product-edition, in RECORD_COLUMNS order."""
    weekly = weekly.sort_values(config.GROUP_KEYS + ["WeeksOut"])
    price = weekly["SalePriceIncVAT"].where(weekly["SalePriceIncVAT"] > 0)
    grouped = weekly.assign(valid_price=price).groupby(config.GROUP_KEYS, sort=True)
    agg = grouped.agg(first_week=("WeeksOut", "min"), last_week=("WeeksOut", "max"),
                      weeks_observed=("WeeksOut", "size"), spring_summer=("SpringSummer", "first"),
                      target=(config.TARGET, "first"), latest_status=("Status", "last"),
                      latest_price=("SalePriceIncVAT", "last"), avg_price=("valid_price", "mean"),
                      avg_actuals=("ActualsPerWeek", "mean"), avg_forecast=("ForecastPerWeek", "mean"),
                      total_actuals=("ActualsPerWeek", "sum"), total_forecast=("ForecastPerWeek", "sum"))
    wide = weekly.set_index(config.GROUP_KEYS + ["WeeksOut"])[["ActualsPerWeek", "ForecastPerWeek", "SalePriceIncVAT"]]
    wide = wide.unstack("WeeksOut").reindex(agg.index)
    matrices = {col: wide[col].reindex(columns=WEEKS).to_numpy(dtype=float)
                for col in ("ActualsPerWeek", "ForecastPerWeek", "SalePriceIncVAT")}
    offset = config.MAX_WEEKS_OUT

    def series(matrix_row: np.ndarray, first: int, last: int) -> list[float | None]:
        values = matrix_row[first + offset:last + offset + 1]
        return [None if np.isnan(v) else round(float(v), 4) for v in values]

    rows = []
    for i, ((edition, product), r) in enumerate(agg.iterrows()):
        first, last = int(r.first_week), int(r.last_week)
        rows.append((
            int(edition), int(product), bool(r.spring_summer),
            None if int(edition) in censored else bool(r.target),
            first, last, int(r.weeks_observed), str(r.latest_status),
            round(float(r.latest_price), 2), clean(round(float(r.avg_price), 2)) if not np.isnan(r.avg_price) else None,
            float(r.avg_actuals), float(r.avg_forecast), float(r.total_actuals), float(r.total_forecast),
            series(matrices["ActualsPerWeek"][i], first, last), series(matrices["ForecastPerWeek"][i], first, last),
            series(matrices["SalePriceIncVAT"][i], first, last)))
    return rows


# ---------------------------------------------------------------------------------------------- loading
def load_frames(conn: Connection, weekly: pd.DataFrame, products: pd.DataFrame,
                censored: tuple[int, ...] = config.CENSORED_EDITIONS) -> dict[str, int]:
    """Upsert reference data and product-edition summaries in one transaction. Idempotent."""
    conn.execute(text("set local statement_timeout = 0"))  # batch job: the API's request timeout does not apply
    editions = edition_rows(weekly, censored)
    conn.execute(text("""
        insert into catalogue_editions (edition_number, season, label_status, first_week, last_week, product_count,
                                        discontinued_count, weekly_rows)
        values (:edition_number, :season, :label_status, :first_week, :last_week, :product_count,
                :discontinued_count, :weekly_rows)
        on conflict (edition_number) do update set season = excluded.season, label_status = excluded.label_status,
          first_week = excluded.first_week, last_week = excluded.last_week, product_count = excluded.product_count,
          discontinued_count = excluded.discontinued_count, weekly_rows = excluded.weekly_rows"""), editions)

    for table, column, values in (("suppliers", "supplier_id", products["Supplier"]),
                                  ("product_categories", "code", products["HierarchyLevel1"]),
                                  ("departments", "code", products["HierarchyLevel2"])):
        conn.execute(text(f"insert into {table} ({column}) select unnest(cast(:ids as integer[])) "
                          f"on conflict ({column}) do nothing"), {"ids": sorted(int(v) for v in values.unique())})

    conn.execute(text("create temp table tmp_products on commit drop as select product_key, supplier_id, "
                      "hierarchy_level1, hierarchy_level2, sourcing, is_seasonal from products with no data"))
    copy_rows(conn, "tmp_products", ["product_key", "supplier_id", "hierarchy_level1", "hierarchy_level2",
                                     "sourcing", "is_seasonal"],
              ((int(r.ProductKey), int(r.Supplier), int(r.HierarchyLevel1), int(r.HierarchyLevel2), str(r.DIorDOM),
                bool(r.Seasonal)) for r in products.itertuples(index=False)))
    conn.execute(text("""
        insert into products (product_key, supplier_id, hierarchy_level1, hierarchy_level2, sourcing, is_seasonal)
        select product_key, supplier_id, hierarchy_level1, hierarchy_level2, sourcing, is_seasonal from tmp_products
        on conflict (product_key) do update set supplier_id = excluded.supplier_id,
          hierarchy_level1 = excluded.hierarchy_level1, hierarchy_level2 = excluded.hierarchy_level2,
          sourcing = excluded.sourcing, is_seasonal = excluded.is_seasonal
        where (products.supplier_id, products.hierarchy_level1, products.hierarchy_level2, products.sourcing,
               products.is_seasonal) is distinct from
              (excluded.supplier_id, excluded.hierarchy_level1, excluded.hierarchy_level2, excluded.sourcing,
               excluded.is_seasonal)"""))

    records = product_edition_rows(weekly, censored)
    conn.execute(text(f"create temp table tmp_per on commit drop as select {', '.join(RECORD_COLUMNS)} "
                      "from product_edition_records with no data"))
    copy_rows(conn, "tmp_per", RECORD_COLUMNS, records)
    updates = ", ".join(f"{c} = excluded.{c}" for c in RECORD_COLUMNS[2:])
    cols = ", ".join(RECORD_COLUMNS)
    conn.execute(text(f"insert into product_edition_records ({cols}) select {cols} from tmp_per "
                      f"on conflict (edition_number, product_key) do update set {updates}"))
    return {"editions": len(editions), "products": len(products), "product_editions": len(records)}


# ---------------------------------------------------------------------------------------------- datasets
def _relative(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(config.PROJECT_ROOT))
    except ValueError:
        return path.name


def upload_to_storage(path: Path, object_path: str) -> None:
    """Upload a file to the private `datasets` bucket (service-role key; job environment only)."""
    import httpx

    settings = get_settings()
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise RuntimeError("--upload needs SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY")
    key = settings.supabase_service_role_key.get_secret_value()
    with open(path, "rb") as fh:
        response = httpx.post(f"{settings.supabase_url.rstrip('/')}/storage/v1/object/datasets/{object_path}",
                              content=fh.read(), timeout=300,
                              headers={"Authorization": f"Bearer {key}", "apikey": key, "x-upsert": "true",
                                       "Content-Type": "application/vnd.apache.parquet"})
    if response.status_code >= 300:
        raise RuntimeError(f"upload failed with HTTP {response.status_code}")


def register_dataset(conn: Connection, name: str, kind: str, source: Path, frame: pd.DataFrame, upload: bool,
                     tmp_dir: Path) -> str:
    sha = file_sha256(source)
    version = sha[:12]
    if upload:
        parquet = tmp_dir / f"{source.stem}.parquet"
        buffer = io.BytesIO()
        frame.to_parquet(buffer, index=False)
        parquet.write_bytes(buffer.getvalue())
        object_path = f"raw/{version}/{source.stem}.parquet"
        upload_to_storage(parquet, object_path)
        bucket, path = "datasets", object_path
    else:
        bucket, path = "local", _relative(source)
    editions = sorted(int(e) for e in frame["CatEdition"].unique()) if "CatEdition" in frame else None
    return conn.execute(text("""
        insert into datasets (name, version, kind, storage_bucket, storage_path, sha256, size_bytes, row_count,
                              editions, schema)
        values (:name, :version, :kind, :bucket, :path, :sha, :size, :rows, :editions, cast(:schema as jsonb))
        on conflict (name, version) do update set storage_bucket = excluded.storage_bucket,
          storage_path = excluded.storage_path
        returning id"""), {"name": name, "version": version, "kind": kind, "bucket": bucket, "path": path,
                           "sha": sha, "size": source.stat().st_size, "rows": len(frame), "editions": editions,
                           "schema": json.dumps({c: str(t) for c, t in frame.dtypes.items()})}).scalar_one()


def run(catalogue_path: Path, products_path: Path, upload: bool = False, triggered_by: str = "cli") -> dict:
    engine = get_engine()
    with engine.begin() as conn:
        run_id = conn.execute(text("insert into data_ingestion_runs (triggered_by) values (:t) returning id"),
                              {"t": triggered_by}).scalar_one()
    try:
        logger.info("loading and validating raw data")
        catalogue, products = load_catalogue(catalogue_path), load_product_details(products_path)
        report = validate_catalogue(catalogue)
        validate_product_details(products)
        report["incomplete_editions"] = find_incomplete_editions(catalogue)
        unexpected = set(report["incomplete_editions"]) - set(config.CENSORED_EDITIONS)
        if unexpected:
            raise ValueError(f"unexpected incomplete editions {sorted(unexpected)}; update CENSORED_EDITIONS first")
        weekly = merge_product_details(catalogue, products)
        import tempfile

        with tempfile.TemporaryDirectory() as tmp, engine.begin() as conn:
            catalogue_id = register_dataset(conn, "CatalogueDiscontinuation", "raw_catalogue", catalogue_path,
                                            catalogue, upload, Path(tmp))
            products_id = register_dataset(conn, "ProductDetails", "raw_products", products_path, products,
                                           upload, Path(tmp))
            logger.info("writing reference data and product-edition summaries")
            counts = load_frames(conn, weekly, products)
            conn.execute(text("""
                update data_ingestion_runs set status = 'succeeded', finished_at = now(), rows_read = :rows,
                  products_written = :products, product_editions_written = :pe, validation_report = cast(:report as jsonb),
                  catalogue_dataset_id = :cid, products_dataset_id = :pid where id = :id"""),
                         {"rows": len(catalogue), "products": counts["products"], "pe": counts["product_editions"],
                          "report": json.dumps(to_jsonable(report)), "cid": catalogue_id, "pid": products_id,
                          "id": run_id})
        logger.info("ingestion finished", extra=counts)
        return {"run_id": str(run_id), **counts}
    except Exception as err:
        with engine.begin() as conn:
            conn.execute(text("update data_ingestion_runs set status = 'failed', finished_at = now(), error = :e "
                              "where id = :id"), {"e": f"{type(err).__name__}: {err}"[:2000], "id": run_id})
        raise


def main(argv=None) -> None:
    parser = setup("Validate the raw Retalix data and load it into the platform database.")
    parser.add_argument("--catalogue", type=Path, default=config.CATALOGUE_PATH)
    parser.add_argument("--products", type=Path, default=config.PRODUCT_DETAILS_PATH)
    parser.add_argument("--upload", action="store_true", help="upload raw files (as Parquet) to Supabase Storage")
    args = parser.parse_args(argv)
    started = datetime.now(timezone.utc)
    result = run(args.catalogue, args.products, upload=args.upload)
    print(json.dumps({**result, "seconds": round((datetime.now(timezone.utc) - started).total_seconds(), 1)}))


if __name__ == "__main__":
    main()
