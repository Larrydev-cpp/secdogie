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
from .train_peer_sdt158 import (
    SteConfig,
    StePeerTrainer,
    TrainingCheckpoint,
    TrainingMetrics,
)

__all__ = [
    "AZRProposer",
    "AZRSolver",
    "AZRTask",
    "AZRTrajectory",
    "CodeBenchReport",
    "DATASET_REGISTRY",
    "DEFAULT_MAX_POETICS_RATIO",
    "DatasetSpec",
    "ETLReport",
    "ExportManifest",
    "IdleAZRScheduler",
    "SelfPlayReport",
    "SteConfig",
    "StePeerTrainer",
    "TRUST_REGION_CLIP",
    "TrainingCheckpoint",
    "TrainingMetrics",
    "export_checkpoint_v2",
    "extract_repo_quadruples",
    "normalize_external_record",
    "run_high_density_etl",
    "run_offline_code_benchmark",
    "verify_export_manifest",
]
