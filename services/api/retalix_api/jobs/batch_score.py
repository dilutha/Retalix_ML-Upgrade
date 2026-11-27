"""Batch scoring: score every product of the scoring editions with the production model and store the results.

* Uses InferenceService.score_edition -> predict.predict_weekly (identical to the Streamlit app and monitor.py).
* Each row stores model version, feature version, horizon, thresholds and the exact feature values used.
* Only the production model may be scored as current; switching models flips `is_current` in one transaction,
  so the dashboard never mixes two models.
* Editions 89-92 are never batch-scored: the final model was trained on them, so scores would be in-sample.

Usage: python -m retalix_api.jobs.batch_score [--editions 93 94]
"""
from __future__ import annotations

import json
import logging
import uuid

from sqlalchemy import text

from product_discontinuation import config
from retalix_ml.inference import InferenceService

from ..core.config import get_settings
from ..database.session import get_engine
from ..services.model_provider import ModelProvider
from .common import clean, copy_rows, setup

logger = logging.getLogger("retalix_api.jobs.batch_score")
COLUMNS = ["edition_number", "product_key", "model_version_id", "feature_version", "horizon", "source",
           "scoring_run_id", "probability", "raw_probability", "risk_band", "flagged", "decision_threshold",
           "medium_floor", "features"]


def _load_service() -> InferenceService:
    provider = ModelProvider()
    provider.load(get_settings())
    if not provider.loaded:
        raise RuntimeError(f"model could not be loaded: {provider.error}")
    return provider.get()


def score(service: InferenceService, editions: list[int], allow_non_production: bool = False,
          allow_missing: bool = False) -> dict:
    run_id = uuid.uuid4()
    summary: dict = {"scoring_run_id": str(run_id), "model_version": service.model_version, "editions": {}}
    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(text("set local statement_timeout = 0"))
        model = conn.execute(text("select id, stage, feature_version from model_versions where version = :v"),
                             {"v": service.model_version}).first()
        if model is None:
            raise RuntimeError(f"model {service.model_version} is not registered; run the registry job first")
        if model.feature_version != service.feature_version:
            raise RuntimeError("feature contract mismatch between the registry and the running code")
        if model.stage != "production" and not allow_non_production:
            raise RuntimeError(f"model {service.model_version} is '{model.stage}', not production")

        for edition in editions:
            if edition not in service.editions:
                raise ValueError(f"edition {edition} is not in the scoring snapshot")
            features, preds = service.score_edition(edition)
            merged = features.merge(preds, on=config.GROUP_KEYS, validate="one_to_one")
            columns = service.columns
            conn.execute(text("create temp table if not exists tmp_predictions on commit drop as "
                              f"select {', '.join(COLUMNS)} from product_predictions with no data"))
            conn.execute(text("truncate tmp_predictions"))
            rows = ((int(r["CatEdition"]), int(r["ProductKey"]), model.id, service.feature_version, service.horizon,
                     "batch", run_id, float(r["probability"]), float(r["raw_probability"]), str(r["risk_category"]),
                     bool(r["predicted_discontinued"]), float(service.bundle["threshold"]),
                     float(service.bundle["risk_medium_floor"]),
                     json.dumps({c: clean(r[c].item() if hasattr(r[c], "item") else r[c]) for c in columns}))
                    for r in merged.to_dict(orient="records"))
            copied = copy_rows(conn, "tmp_predictions", COLUMNS, rows)
            missing = conn.execute(text("""
                select count(*) from tmp_predictions t left join product_edition_records r
                  on r.edition_number = t.edition_number and r.product_key = t.product_key
                where r.id is null""")).scalar_one()
            if missing and not allow_missing:
                raise RuntimeError(f"{missing} scored products of edition {edition} are not in the database; "
                                   "run the ingestion job first")
            cols = ", ".join(COLUMNS)
            written = conn.execute(text(f"""
                insert into product_predictions ({cols})
                select {', '.join('t.' + c for c in COLUMNS)} from tmp_predictions t
                join product_edition_records r on r.edition_number = t.edition_number and r.product_key = t.product_key
                on conflict (edition_number, product_key, model_version_id) where source = 'batch'
                do update set probability = excluded.probability, raw_probability = excluded.raw_probability,
                  risk_band = excluded.risk_band, flagged = excluded.flagged, features = excluded.features,
                  decision_threshold = excluded.decision_threshold, medium_floor = excluded.medium_floor,
                  feature_version = excluded.feature_version, scoring_run_id = excluded.scoring_run_id,
                  scored_at = now()""")).rowcount
            conn.execute(text("update product_predictions set is_current = false where edition_number = :e "
                              "and is_current and model_version_id <> :m"), {"e": edition, "m": model.id})
            conn.execute(text("update product_predictions set is_current = true where edition_number = :e "
                              "and source = 'batch' and model_version_id = :m and not is_current"),
                         {"e": edition, "m": model.id})
            bands = preds["risk_category"].value_counts().to_dict()
            summary["editions"][edition] = {"scored": copied, "written": int(written), "skipped_missing": int(missing),
                                            "bands": {k: int(v) for k, v in bands.items()}}
            logger.info("scored edition", extra={"edition": edition, "scored": copied, "written": written})
    return summary


def main(argv=None) -> None:
    parser = setup("Score the scoring editions with the production model.")
    parser.add_argument("--editions", type=int, nargs="+", default=None,
                        help="default: held-out test edition and live editions in the scoring snapshot")
    parser.add_argument("--allow-non-production", action="store_true")
    parser.add_argument("--allow-missing", action="store_true")
    args = parser.parse_args(argv)
    service = _load_service()
    editions = args.editions or [e for e in service.editions
                                 if e == config.TEST_EDITION or e in config.CENSORED_EDITIONS]
    print(json.dumps(score(service, editions, args.allow_non_production, args.allow_missing), indent=2))


if __name__ == "__main__":
    main()
