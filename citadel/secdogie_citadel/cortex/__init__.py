"""The cortex: SecDogie's own decision model, a network of spiking neurons that learns and improves itself.

- ``questions``: the Socratic questions; every answer is one answer neuron.
- ``senses``: what is said becomes input spikes (no table of words).
- ``neurons``: leaky integrate-and-fire neurons, some with adaptive thresholds, and the answer neurons.
- ``plasticity``: e-prop (eligibility traces times a broadcast learning signal), neuromodulated.
- ``hippocampus``: experiences kept at once and recalled by neural similarity.
- ``familiar``: what it has met before; the unfamiliar is what it is not sure of and what it looks up.
- ``sleep``: replay and consolidation, pruning, growth, renewal.
- ``curriculum``: lessons, the external model's judgments it learns from.
- ``genome``, ``core``: one cortex and its generations.
- ``exam``, ``improver``, ``rsi``, ``life``: self-examination and recursive self-improvement.
"""
from __future__ import annotations

from .core import Cortex, Understanding
from .corpus import (
    ALLOWED_CATEGORIES,
    CAT_CODE_QUADRUPLE,
    CAT_DENSE_APHORISM,
    CAT_FIRST_PRINCIPLES,
    CAT_FORMAL_MATH,
    SEED_HIGH_DENSITY_CORPUS,
    AdmissionVerdict,
    CorpusEntry,
    CorpusGate,
    default_corpus_gate,
    extract_ast_signature,
    information_density,
)
from .episode_vsa import (
    EPISODE_ROLES,
    MAX_EPISODE_SLOTS,
    CleanupCodebook,
    CleanupMatch,
    bind_episode,
    decode_episode,
    decode_role,
    unbind_role,
)
from .hippocampus import ConcreteAnchor, ConcreteHit, slot_compatibility
from .questions import QUESTIONS
from .shard import (
    EXACT,
    LOCAL_RECURRENT,
    NetShard,
    ShardedRunResult,
    ShardMesh,
    ShardNode,
    ShardVerificationError,
    pack_spikes,
    partition_net,
    unpack_spikes,
)
from .ternary_core import (
    ALLOWED_COORD_DIMS,
    MAGIC_SDT158,
    ActivationPacket,
    CoordHit,
    HighDimCoordStore,
    PipelineRunReport,
    PipelineStageNode,
    TernaryLinear,
    TernaryPipelineMesh,
    TernarySparseNet,
    dequantize_int8_block,
    encode_high_dim_coord,
    pack_ternary_2bit,
    quantize_int8_block,
    quantize_ternary_absmean,
    unpack_ternary_2bit,
)
from .vsa_cortex import AssociativeVSACortex, System2Refiner, fuse_bimodal, hemisphere_jsd

__all__ = [
    "ALLOWED_CATEGORIES",
    "ALLOWED_COORD_DIMS",
    "ActivationPacket",
    "AdmissionVerdict",
    "AssociativeVSACortex",
    "CAT_CODE_QUADRUPLE",
    "CAT_DENSE_APHORISM",
    "CAT_FIRST_PRINCIPLES",
    "CAT_FORMAL_MATH",
    "CleanupCodebook",
    "CleanupMatch",
    "ConcreteAnchor",
    "ConcreteHit",
    "CoordHit",
    "CorpusEntry",
    "CorpusGate",
    "Cortex",
    "EPISODE_ROLES",
    "EXACT",
    "HighDimCoordStore",
    "LOCAL_RECURRENT",
    "MAGIC_SDT158",
    "MAX_EPISODE_SLOTS",
    "NetShard",
    "PipelineRunReport",
    "PipelineStageNode",
    "QUESTIONS",
    "SEED_HIGH_DENSITY_CORPUS",
    "ShardMesh",
    "ShardNode",
    "ShardVerificationError",
    "ShardedRunResult",
    "System2Refiner",
    "TernaryLinear",
    "TernaryPipelineMesh",
    "TernarySparseNet",
    "Understanding",
    "bind_episode",
    "decode_episode",
    "decode_role",
    "default_corpus_gate",
    "dequantize_int8_block",
    "encode_high_dim_coord",
    "extract_ast_signature",
    "fuse_bimodal",
    "hemisphere_jsd",
    "information_density",
    "pack_spikes",
    "pack_ternary_2bit",
    "partition_net",
    "quantize_int8_block",
    "quantize_ternary_absmean",
    "slot_compatibility",
    "unbind_role",
    "unpack_spikes",
    "unpack_ternary_2bit",
]
