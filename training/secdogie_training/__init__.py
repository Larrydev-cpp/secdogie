"""SecDogie offline high-density ETL, 1.58-bit STE QAT training, SDT158 v2 export, and AZR self-play."""
from __future__ import annotations

from .azr_self_play import (
    TRUST_REGION_CLIP,
    AZRProposer,
    AZRSolver,
    AZRTask,
    AZRTrajectory,
    IdleAZRScheduler,
    SelfPlayReport,
)
from .build_canonical_basis import (
    CanonicalBasisBuildReport,
    build_canonical_basis,
    build_canonical_concept_catalog,
    verify_weight_manifest,
)
from .etl_corpus import (
    DATASET_REGISTRY,
    DEFAULT_MAX_POETICS_RATIO,
    DatasetSpec,
    ETLReport,
    extract_repo_quadruples,
    normalize_external_record,
    run_high_density_etl,
)
from .export_sdt158_v2 import (
    CodeBenchReport,
    ExportManifest,
    export_checkpoint_v2,
    run_offline_code_benchmark,
    verify_export_manifest,
)
from .one_pass_ingest import (
    OnePassIngestReport,
    run_one_pass_ingest,
)
from .train_peer_sdt158 import (
    SteConfig,
    StePeerTrainer,
    TrainingCheckpoint,
    TrainingMetrics,
)

__all__ = [
    "DATASET_REGISTRY",
    "DEFAULT_MAX_POETICS_RATIO",
    "TRUST_REGION_CLIP",
    "AZRProposer",
    "AZRSolver",
    "AZRTask",
    "AZRTrajectory",
    "CanonicalBasisBuildReport",
    "CodeBenchReport",
    "DatasetSpec",
    "ETLReport",
    "ExportManifest",
    "IdleAZRScheduler",
    "OnePassIngestReport",
    "SelfPlayReport",
    "SteConfig",
    "StePeerTrainer",
    "TrainingCheckpoint",
    "TrainingMetrics",
    "build_canonical_basis",
    "build_canonical_concept_catalog",
    "export_checkpoint_v2",
    "extract_repo_quadruples",
    "normalize_external_record",
    "run_high_density_etl",
    "run_offline_code_benchmark",
    "run_one_pass_ingest",
    "verify_export_manifest",
    "verify_weight_manifest",
]
