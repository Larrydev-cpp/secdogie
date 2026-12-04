"""Compile & freeze the global 16,384-dim Canonical Coordinate Basis (``born/canonical_basis_16k.bin``).

Pure-CPU deterministic compiler that solves cross-device coordinate alignment without
committing multi-GB model weights to Git:

1. Synthesizes **256 foundational first-principles concepts** across 4 balanced domains
   (64 STEM/Physics principles, 64 Formal Math axioms, 64 Code AST & Systems roles,
   64 OS-native Zero-Pixel AccessibilityTree / HID roles) into bit-packed 16,384-dim
   bipolar basis vectors (``{-1, +1}``) with domain superposition.
2. Freezes the deterministic sparse Johnson-Lindenstrauss projection table
   (``16384 x 4`` uint8 slot indices + int8 signs).
3. Calibrates the 8-level x 2-stage Product-RVQ codebooks ``(8, 2, 256, 8)`` on pure CPU
   via deterministic k-means over canonical concept projections, ``SEED_HIGH_DENSITY_CORPUS``
   entries, and pairwise/triple structural bindings.
4. Writes ``born/canonical_basis_16k.bin`` (~0.8 MB, strictly ``<= 20 MB``, magic ``SDBAS16K``,
   payload SHA-256 verified) and ``born/weight_manifest.json`` describing both the committed
   canonical basis and external un-tracked multi-GB NVMe/R2/HF memory shards.

Strictly zero third-party pretrained weights, zero pixels (Red Lines R1 & R3).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from secdogie_citadel.cortex.corpus import SEED_HIGH_DENSITY_CORPUS
from secdogie_citadel.cortex.hippocampal_anchor import (
    _CANONICAL_HEADER_STRUCT,
    CANONICAL_BASIS_MAX_BYTES,
    CANONICAL_BASIS_VERSION,
    MAGIC_CANONICAL_BASIS,
    RVQ_LEVELS,
    RVQ_SUBSPACE_DIM,
    RVQ16KQuantizer,
    load_canonical_basis,
)
from secdogie_citadel.cortex.ternary_core import KANERVA_DIM

_STEM_CONCEPTS: tuple[tuple[str, str], ...] = (
    ("energy_conservation", "Total energy of an isolated physical system remains invariant over time."),
    ("momentum_conservation", "Linear momentum is conserved under spatial translation symmetry."),
    ("angular_momentum", "Angular momentum is conserved under rotational invariance."),
    ("noether_theorem", "Every differentiable symmetry of action yields a conserved current."),
    ("second_law_entropy", "Entropy of an isolated thermodynamic system never decreases."),
    ("boltzmann_entropy", "Entropy equals k_B times natural logarithm of accessible microstates."),
    ("landauer_limit", "Erasing one bit of information dissipates at least k_B T ln 2 heat."),
    ("carnot_efficiency", "Maximum heat engine efficiency is 1 minus T_cold over T_hot."),
    ("least_action", "Physical trajectories extremize the time integral of the Lagrangian."),
    ("hamiltonian_flow", "Phase-space volume is preserved under Hamiltonian evolution."),
    ("maxwell_gauss", "Electric flux through a closed surface is proportional to enclosed charge."),
    ("maxwell_faraday", "Time-varying magnetic flux induces a circulating electric field."),
    ("maxwell_ampere", "Electric current and displacement current generate magnetic curl."),
    ("ohm_law", "Current density scales linearly with electric field in ohmic conductors."),
    ("kirchhoff_current", "Algebraic sum of currents entering any circuit node equals zero."),
    ("kirchhoff_voltage", "Algebraic sum of potential differences around any closed loop is zero."),
    ("navier_stokes", "Momentum balance governing viscous incompressible fluid velocity fields."),
    ("continuity_equation", "Local density rate of change plus divergence of flux equals zero."),
    ("fourier_transform", "Decomposes time or space signals into orthogonal harmonic frequencies."),
    ("laplace_transform", "Maps linear differential equations into algebraic s-domain relations."),
    ("wave_equation", "Second time derivative equals c squared times spatial Laplacian."),
    ("heat_diffusion", "Temperature change rate is proportional to spatial Laplacian."),
    ("poisson_equation", "Laplacian of scalar potential equals negative source density."),
    ("coulomb_inverse_square", "Electrostatic force decays inversely with squared distance."),
    ("gravitation_newton", "Gravitational attraction is proportional to product of masses over r^2."),
    ("special_relativity", "Speed of light is invariant across all inertial reference frames."),
    ("mass_energy", "Rest energy equals invariant mass times speed of light squared."),
    ("heisenberg_uncertainty", "Non-commuting observables satisfy delta_x delta_p >= hbar / 2."),
    ("schrodinger_unitary", "Quantum state vectors evolve unitarily under the Hamiltonian operator."),
    ("pauli_exclusion", "No two identical fermions occupy the same quantum state simultaneously."),
    ("planck_quantization", "Electromagnetic oscillator energy is quantized in multiples of h nu."),
    ("shannon_entropy", "Expected information content H(X) = -sum p(x) log2 p(x) bits."),
    ("channel_capacity", "Noisy channel supports reliable rate up to max mutual information."),
    ("nyquist_shannon", "Bandlimited signal is reconstructed when sampled above 2 f_max."),
    ("mutual_information", "Reduction in uncertainty of one variable from observing another."),
    ("kl_divergence", "Asymmetric relative entropy measuring distribution mismatch in nats."),
    ("data_processing_ineq", "Post-processing cannot increase mutual information about a source."),
    ("kolmogorov_complexity", "Shortest program length that deterministically outputs a string."),
    ("mdl_principle", "Best hypothesis minimizes code length of model plus residual data."),
    ("bayesian_inference", "Posterior belief is proportional to likelihood times prior belief."),
    ("solomonoff_induction", "Simplicity-weighted universal prior over computable environments."),
    ("markov_property", "Future state distribution depends only on present state given history."),
    ("bellman_optimality", "Optimal policy value satisfies recursive local step optimality."),
    ("lyapunov_stability", "System equilibrium is stable if a positive-definite energy never grows."),
    ("control_feedback", "Closed-loop negative feedback suppresses disturbance and drift."),
    ("free_energy_principle", "Self-organizing systems minimize variational prediction error."),
    ("predictive_coding", "Hierarchical cortex propagates predictions down and residuals up."),
    ("hebbian_plasticity", "Co-active pre- and post-synaptic neurons strengthen local conductance."),
    ("eligibility_trace", "Local synaptic memory bridges delayed reward signals without backprop."),
    ("homeostatic_scaling", "Global firing-rate regulation prevents runaway neural saturation."),
    ("sparse_distributed_mem", "High-dimensional random addresses yield exponential associative capacity."),
    ("hippocampal_indexing", "Compact hippocampal tags bind distributed neocortical memory ensembles."),
    ("complementary_learning", "Fast episodic hippocampus complements slow structured neocortex."),
    ("systems_consolidation", "Offline sleep replay distills episodic traces into abstract rules."),
    ("causal_intervention", "Do-operator breaks incoming edges to distinguish causation from correlation."),
    ("counterfactual_query", "Evaluates alternative outcome under identical exogenous noise."),
    ("dimensional_analysis", "Physical equations must be invariant across compatible unit scales."),
    ("scaling_law", "Power-law relationship linking capacity, resolution, and error decay."),
    ("phase_transition", "Sharp macroscopic shift triggered across a critical parameter threshold."),
    ("renormalization_group", "Coarse-graining preserves invariant laws across spatial scales."),
    ("chemical_equilibrium", "Forward and reverse reaction rates balance at minimal Gibbs energy."),
    ("catalytic_lowering", "Catalyst lowers activation barrier without altering net free energy."),
    ("darwinian_selection", "Variation, heritability, and differential fitness drive adaptation."),
    ("cellular_homeostasis", "Active boundary transport maintains internal non-equilibrium order."),
)

_MATH_CONCEPTS: tuple[tuple[str, str], ...] = (
    ("peano_zero", "Zero is a natural number and not the successor of any natural number."),
    ("peano_successor", "Successor function is injective on the set of natural numbers."),
    ("peano_induction", "Base case and inductive step establish truth for all natural numbers."),
    ("zfc_extensionality", "Two sets are equal iff they contain exactly the same elements."),
    ("zfc_pairing", "For any two sets there exists a set containing exactly those two."),
    ("zfc_union", "Union over any family of sets yields a valid set."),
    ("zfc_powerset", "Collection of all subsets of a set forms a set of strictly larger size."),
    ("zfc_infinity", "There exists an inductive set containing zero and closed under successor."),
    ("zfc_foundation", "Every non-empty set has a membership-minimal element."),
    ("equivalence_relation", "Relation that is reflexive, symmetric, and transitive partitions a set."),
    ("partial_order", "Relation that is reflexive, antisymmetric, and transitive forms a poset."),
    ("lattice_meet_join", "Poset where every pair has greatest lower bound and least upper bound."),
    ("monoid_structure", "Set with associative binary operation and two-sided identity element."),
    ("group_axioms", "Monoid in which every element admits a two-sided inverse."),
    ("abelian_group", "Group whose binary operation is commutative for all elements."),
    ("ring_structure", "Abelian additive group with associative multiplication distributing over addition."),
    ("field_structure", "Commutative ring where every nonzero element is multiplicatively invertible."),
    ("homomorphism", "Structure-preserving map between algebraic objects."),
    ("isomorphism", "Bijective homomorphism with structure-preserving inverse."),
    ("vector_space", "Module over a field closed under linear combinations."),
    ("linear_independence", "Only trivial zero combination yields the zero vector."),
    ("basis_dimension", "Minimal spanning linearly independent set fixes space dimension."),
    ("inner_product", "Positive-definite conjugate-symmetric bilinear form inducing norm and angle."),
    ("cauchy_schwarz", "Absolute inner product never exceeds product of Euclidean norms."),
    ("triangle_inequality", "Norm of sum never exceeds sum of individual norms."),
    ("orthogonality", "Vectors with zero inner product decouple squared Euclidean norms."),
    ("johnson_lindenstrauss", "Random low-dim projections preserve pairwise distances within epsilon."),
    ("spectral_eigenvalue", "Invariant direction where linear operator acts by scalar multiplication."),
    ("svd_decomposition", "Any matrix factors into orthogonal rotations and nonnegative singular scales."),
    ("rank_nullity", "Domain dimension equals image rank plus kernel nullity."),
    ("determinant_volume", "Signed scaling factor of oriented volume under a linear map."),
    ("positive_semidefinite", "Symmetric matrix with nonnegative quadratic form and eigenvalues."),
    ("convex_set", "Contains every line segment connecting any two of its points."),
    ("jensen_inequality", "Convex function of expectation is at most expectation of function."),
    ("gradient_descent", "Iterative step opposite local gradient lowers smooth objective."),
    ("lagrange_multipliers", "Constrained optimum aligns objective gradient with constraint normals."),
    ("chain_rule", "Derivative of composed maps equals product of local Jacobians."),
    ("fundamental_calculus", "Definite integral of derivative equals net boundary difference."),
    ("taylor_expansion", "Smooth function approximated locally by derivative polynomial series."),
    ("banach_fixed_point", "Contraction mapping on complete metric space has unique fixed point."),
    ("bayes_theorem", "Conditional probability P(A|B) = P(B|A) P(A) / P(B)."),
    ("law_large_numbers", "Sample average of i.i.d. variables converges to true expectation."),
    ("central_limit_theorem", "Normalized sums of finite-variance variables converge to Gaussian."),
    ("markov_inequality", "Tail probability of nonnegative variable bounded by mean over threshold."),
    ("chebyshev_inequality", "Deviation tail bounded by variance over squared radius."),
    ("hoeffding_bound", "Exponential concentration of bounded independent random sums."),
    ("pigeonhole_principle", "Mapping >n items into n buckets forces at least one collision."),
    ("inclusion_exclusion", "Alternating sum of intersection cardinalities yields exact union size."),
    ("euler_identity", "Complex exponential satisfies e^(i pi) + 1 = 0."),
    ("fundamental_arithmetic", "Every integer >1 has a unique prime power factorization."),
    ("modular_arithmetic", "Equivalence classes modulo n form the quotient ring Z/nZ."),
    ("chinese_remainder", "Pairwise coprime moduli uniquely determine residue tuple product."),
    ("fermat_little", "For prime p not dividing a, a^(p-1) is congruent to 1 mod p."),
    ("graph_bfs_shortest", "Breadth-first search yields exact minimum-hop paths in unweighted graphs."),
    ("graph_pagerank_ppr", "Personalized PageRank stationary distribution tracks multi-hop proximity."),
    ("dijkstra_algorithm", "Greedy relaxation finds shortest paths under nonnegative edge weights."),
    ("master_theorem", "Asymptotic complexity of divide-and-conquer recurrence T(n)=aT(n/b)+f(n)."),
    ("lambda_alpha_equiv", "Bound variable renaming preserves lambda-term denotational semantics."),
    ("lambda_beta_reduce", "Function application substitutes argument expression for formal parameter."),
    ("hoare_triple", "Precondition {P} command {Q} establishes partial correctness postcondition."),
    ("loop_invariant", "Predicate preserved by each iteration proving loop termination output."),
    ("modus_ponens", "From P and P implies Q, infer Q soundly."),
    ("proof_contradiction", "Deriving falsum from negated claim establishes claim classically."),
    ("structural_induction", "Proves properties over recursively defined AST and algebraic types."),
)

_CODE_AST_CONCEPTS: tuple[tuple[str, str], ...] = (
    ("ast_module", "Top-level compilation unit holding imports, definitions, and docstrings."),
    ("ast_function_def", "Named callable abstraction with formal parameters and body block."),
    ("ast_async_function", "Coroutine function suspending cleanly across asynchronous I/O waits."),
    ("ast_class_def", "Composite record type bundling invariants, attributes, and methods."),
    ("ast_return", "Terminates function activation frame yielding a typed return value."),
    ("ast_assign", "Binds evaluated right-hand expression to target identifier slot."),
    ("ast_aug_assign", "In-place compound update operator modifying target binding."),
    ("ast_for_loop", "Bounded iteration traversing finite sequence or iterator protocol."),
    ("ast_while_loop", "Condition-guarded iteration requiring explicit termination variant."),
    ("ast_if_branch", "Deterministic conditional control split guarding alternate blocks."),
    ("ast_with_context", "Scoped RAII resource manager guaranteeing deterministic cleanup."),
    ("ast_try_except", "Structured error boundary catching explicitly typed failure modes."),
    ("ast_raise", "Explicit fail-closed propagation of domain or invariant violation."),
    ("ast_assert", "Executable invariant verification terminating on broken assumption."),
    ("ast_import", "Explicit acyclic dependency edge resolving external module symbol."),
    ("ast_call", "Invocation edge binding caller arguments to callee formal signature."),
    ("ast_bin_op", "Binary algebraic, bitwise, or structural combination of two operands."),
    ("ast_unary_op", "Single-operand negation, complement, or logical inversion."),
    ("ast_bool_op", "Short-circuiting logical conjunction or disjunction expression."),
    ("ast_compare", "Chained relational or membership comparison yielding boolean predicate."),
    ("ast_list_comp", "Declarative map-filter comprehension constructing finite sequence."),
    ("ast_dict_comp", "Declarative comprehension constructing key-value associative mapping."),
    ("ast_lambda", "Anonymous pure inline function term for higher-order combinators."),
    ("ast_yield", "Lazy streaming generator step producing bounded-memory items."),
    ("ast_await", "Explicit suspension point awaiting resolved coroutine future."),
    ("ast_subscript", "Indexed projection or contiguous slice over sequence or tensor."),
    ("ast_attribute", "Field lookup edge resolving symbol within receiver namespace."),
    ("ast_decorator", "Higher-order wrapper transforming callable or class definition."),
    ("ast_type_annotation", "Static structural contract documenting input and output types."),
    ("ast_dataclass", "Value-object declaration generating init, equality, and immutability."),
    ("pure_function", "Deterministic output solely from arguments with zero side effects."),
    ("idempotency", "Applying an operation repeatedly produces the same state as once."),
    ("immutability", "Frozen value prohibits aliasing mutation bugs across threads."),
    ("referential_transp", "Expression can be replaced by its value without changing behavior."),
    ("egraph_rewrite", "Equality saturation explores equivalent AST terms compactly."),
    ("code_quadruple", "Symbol, signature, ego-subgraph, and executable verification test."),
    ("single_pass_stream", "O(1)-epoch streaming ingestion without redundant disk thrashing."),
    ("mmap_zero_copy", "Read-only virtual memory mapping delegates paging directly to OS."),
    ("product_key_index", "Factored sub-key routing achieves O(sqrt(N)) sparse slot lookup."),
    ("ternary_quant_158", "Absmean quantization packs weights strictly into {-1, 0, +1}."),
    ("base3_5in1_pack", "Packs 5 ternary trits (3^5=243 <= 256) into a single byte."),
    ("delta_varint", "Sorted sparse index compression using gap differences and varints."),
    ("ring_buffer", "Fixed-capacity circular queue offering O(1) bounded push and pop."),
    ("hash_table", "Key-indexed associative array with expected O(1) lookup latency."),
    ("merkle_dag", "Content-addressed acyclic graph enabling tamper-evident delta sync."),
    ("hlc_clock", "Hybrid Logical Clock combining wall time with monotonic causality."),
    ("crdt_merge", "Commutative associative idempotent state merge without coordination."),
    ("crc16_ccitt", "16-bit cyclic redundancy check detecting wire corruption fail-closed."),
    ("sha256_digest", "Collision-resistant 256-bit cryptographic integrity commitment."),
    ("blake2b_hash", "Fast keyed/personalized cryptographic digest for content addressing."),
    ("ed25519_signature", "Deterministic elliptic-curve signature proving node identity DID."),
    ("e2ee_envelope", "End-to-end encrypted ciphertext preventing cloud plaintext access."),
    ("fail_closed_gate", "Rejects malformed, unverified, or forbidden payloads by default."),
    ("trust_region_clip", "Bounds fast-weight delta norm to prevent catastrophic drift."),
    ("atomic_rollback", "Restores exact pre-update snapshot whenever verification fails."),
    ("sandbox_subprocess", "Isolated execution boundary enforcing strict CPU and wall timeouts."),
    ("backpressure", "Downstream saturation signal throttling upstream producer cadence."),
    ("circuit_breaker", "Trips open on repeated failures to isolate cascading outages."),
    ("dead_letter_queue", "Captures rejected messages for audit without stalling main stream."),
    ("dependency_inversion", "High-level policy depends on minimal protocol, not concrete I/O."),
    ("schema_versioning", "Explicit magic header and version guard safe binary evolution."),
    ("unit_test_oracle", "Automated deterministic assertion verifying behavioral contract."),
    ("property_based_test", "Verifies algebraic invariants across wide input equivalence classes."),
    ("deterministic_seed", "Fixed PRNG seed guaranteeing bit-exact reproducible compilation."),
)

_OS_A11Y_CONCEPTS: tuple[tuple[str, str], ...] = (
    ("a11y_window", "Top-level OS window semantic container in UIA/AX/AT-SPI2 tree."),
    ("a11y_dialog", "Transient modal or modeless prompt requiring explicit user decision."),
    ("a11y_pane", "Generic structural viewport subdivision hosting child controls."),
    ("a11y_document", "Structured editable or readable text/DOM content root node."),
    ("a11y_button", "Invokable discrete action trigger exposing name and enabled state."),
    ("a11y_checkbox", "Binary or tri-state toggle control storing checked boolean state."),
    ("a11y_radio_button", "Mutually exclusive single-choice option inside a radio group."),
    ("a11y_combobox", "Selectable dropdown list optionally paired with text entry field."),
    ("a11y_edit", "Single- or multi-line semantic text input exposing value pattern."),
    ("a11y_static_text", "Non-interactive semantic label describing neighboring controls."),
    ("a11y_hyperlink", "Navigational reference node triggering URI or view transition."),
    ("a11y_menu", "Popup list of hierarchical command items scoped to active target."),
    ("a11y_menubar", "Persistent application command strip hosting top-level menus."),
    ("a11y_menuitem", "Individual invokable or expandable entry within a menu container."),
    ("a11y_tab", "Container indexing mutually exclusive workspace views by tab bar."),
    ("a11y_tab_item", "Single selectable tab header switching active view panel."),
    ("a11y_tree", "Hierarchical collapsible outline representing nested entities."),
    ("a11y_tree_item", "Single node inside a tree view exposing expand/collapse state."),
    ("a11y_list", "Linear ordered collection of selectable semantic list items."),
    ("a11y_list_item", "Individual element inside a list exposing index and selection."),
    ("a11y_table", "Two-dimensional grid exposing structured row and column headers."),
    ("a11y_datagrid", "Interactive sortable table exposing cell selection and editing."),
    ("a11y_cell", "Atomic table element indexed by row and column coordinates."),
    ("a11y_header", "Column or row caption labeling semantic meaning of grid cells."),
    ("a11y_scrollbar", "Range controller exposing viewport offset and scroll extent."),
    ("a11y_slider", "Continuous bounded numeric range control with step increment."),
    ("a11y_spinner", "Numeric stepper exposing increment and decrement triggers."),
    ("a11y_progressbar", "Read-only completion ratio indicator for background operations."),
    ("a11y_statusbar", "Footer region publishing concise ambient application telemetry."),
    ("a11y_toolbar", "Compact horizontal grouping of high-frequency action buttons."),
    ("a11y_tooltip", "Ephemeral descriptive hint attached to focused semantic control."),
    ("a11y_group", "Labeled logical fieldset clustering related form elements."),
    ("a11y_heading", "Ranked structural outline title anchoring document navigation."),
    ("a11y_navigation", "Landmark region enclosing primary site or app route links."),
    ("a11y_main", "Primary content landmark bypassing repetitive chrome navigation."),
    ("a11y_region", "Named landmark segment isolating an independent widget area."),
    ("a11y_alert", "High-priority assertive status event announcing urgent condition."),
    ("a11y_live_region", "Polite dynamic text stream broadcasting asynchronous updates."),
    ("a11y_image_alt", "Pure textual accessibility description with zero pixel readout."),
    ("act_invoke", "Semantic default trigger equivalent to activating a button."),
    ("act_toggle", "Flips boolean check/press state of a toggleable control."),
    ("act_expand", "Opens collapsed subtree, accordion, or dropdown menu."),
    ("act_collapse", "Closes expanded subtree or popup without triggering commit."),
    ("act_select", "Marks target item selected within container selection model."),
    ("act_set_value", "Assigns validated text or numeric value via native A11y pattern."),
    ("act_focus", "Moves keyboard input focus directly onto target semantic node."),
    ("act_scroll", "Advances scrollable container by semantic line or page delta."),
    ("act_key_chord", "Injects OS-native HID keyboard shortcut without screen capture."),
    ("act_pointer_click", "Dispatches HID click at semantic bounding-box centroid only."),
    ("act_context_menu", "Opens secondary action menu attached to focused semantic node."),
    ("act_win_activate", "Brings target application window to foreground focus safely."),
    ("act_win_minimize", "Minimizes window while preserving background process state."),
    ("act_win_close", "Requests graceful application window close honoring prompts."),
    ("state_enabled", "Control accepts user or agent semantic actions."),
    ("state_disabled", "Control is inert and rejects interaction attempts."),
    ("state_focused", "Control currently holds active OS keyboard focus."),
    ("state_selected", "Item participates in active container selection set."),
    ("state_checked", "Toggle control is presently in active true state."),
    ("state_expanded", "Collapsible parent currently exposes child semantic nodes."),
    ("state_readonly", "Value is inspectable via A11y tree but refuses mutation."),
    ("state_required", "Form submission requires a non-empty valid value in field."),
    ("state_busy", "Target region is mid-transition; defer mutation until settled."),
    ("state_modal", "Foreground dialog blocks interaction with underlying windows."),
    ("policy_zero_pixel", "Hard red-line invariant: zero BitBlt, DXGI, or screenshot access."),
)


def build_canonical_concept_catalog() -> list[dict[str, str]]:
    """Return exactly 256 deterministic canonical foundation concepts across 4 pillars."""
    catalog: list[dict[str, str]] = []
    groups = (
        ("stem", _STEM_CONCEPTS),
        ("math", _MATH_CONCEPTS),
        ("code_ast", _CODE_AST_CONCEPTS),
        ("os_a11y", _OS_A11Y_CONCEPTS),
    )
    for domain, items in groups:
        for label, definition in items:
            catalog.append(
                {
                    "id": f"{domain}:{label}",
                    "domain": domain,
                    "label": label,
                    "definition": definition,
                }
            )
    assert len(catalog) == 256, f"Expected 256 canonical concepts, got {len(catalog)}"
    return catalog


def _blake_bipolar(key: str, dim: int, *, person: bytes) -> np.ndarray:
    """Expand a key deterministically into a balanced ``{-1, +1}`` vector of length ``dim``."""
    n_bytes = dim // 8
    chunks: list[bytes] = []
    counter = 0
    while sum(len(c) for c in chunks) < n_bytes:
        digest = hashlib.blake2b(
            f"{counter}:{key}".encode(),
            digest_size=64,
            person=person,
        ).digest()
        chunks.append(digest)
        counter += 1
    raw = b"".join(chunks)[:n_bytes]
    bits = np.unpackbits(np.frombuffer(raw, dtype=np.uint8), bitorder="little")[:dim]
    return np.where(bits > 0, 1.0, -1.0).astype(np.float32)


def _kmeans_subspace(
    data: np.ndarray,
    k: int,
    *,
    iters: int = 8,
    rng: np.random.Generator,
) -> np.ndarray:
    """Fast deterministic pure-CPU k-means for one 8-dim RVQ subspace (``(N, 8) -> (k, 8)``)."""
    n, d = data.shape
    if n >= k:
        init_idx = rng.choice(n, size=k, replace=False)
        centers = data[init_idx].copy()
    else:
        centers = np.zeros((k, d), dtype=np.float32)
        centers[:n] = data
        if k > n:
            extra = rng.standard_normal((k - n, d)).astype(np.float32)
            norms = np.linalg.norm(extra, axis=1, keepdims=True) + 1e-6
            scale = float(np.mean(np.linalg.norm(data, axis=1)) + 1e-6)
            centers[n:] = (extra / norms) * scale

    x_sq = np.sum(data * data, axis=1, keepdims=True)  # (N, 1)
    for _ in range(max(1, iters)):
        c_sq = np.sum(centers * centers, axis=1)[None, :]  # (1, k)
        dists = x_sq + c_sq - 2.0 * (data @ centers.T)
        assign = np.argmin(dists, axis=1)
        min_d = dists[np.arange(n), assign]

        new_centers = np.zeros_like(centers)
        counts = np.bincount(assign, minlength=k)
        np.add.at(new_centers, assign, data)
        non_empty = counts > 0
        new_centers[non_empty] /= counts[non_empty, None].astype(np.float32)

        # Re-seed any empty centroids with the highest-distortion samples deterministically
        empty_ids = np.flatnonzero(~non_empty)
        if empty_ids.size > 0:
            worst = np.argsort(-min_d)
            for j, cid in enumerate(empty_ids):
                new_centers[cid] = data[worst[j % n]]
        centers = new_centers
    return centers.astype(np.float32)


def _project_bipolar_16k(
    vec_bipolar: np.ndarray,
    proj_slots: np.ndarray,
    proj_signs: np.ndarray,
    proj_dim: int,
) -> np.ndarray:
    """Project a 16,384-dim bipolar vector through the frozen 4-hash sparse JL table."""
    out = np.zeros(proj_dim, dtype=np.float32)
    weighted = vec_bipolar[:, None] * proj_signs.astype(np.float32)
    np.add.at(out, proj_slots.ravel(), weighted.ravel())
    norm = float(np.linalg.norm(out))
    return out / norm if norm > 1e-6 else out


@dataclass(frozen=True)
class CanonicalBasisBuildReport:
    basis_path: Path
    manifest_path: Path
    size_bytes: int
    file_sha256: str
    payload_sha256: str
    num_concepts: int
    mean_rvq_cosine: float


def build_canonical_basis(
    output_dir: str | Path = "born",
    *,
    dim: int = KANERVA_DIM,
    proj_dim: int = RVQ_SUBSPACE_DIM,
    levels: int = RVQ_LEVELS,
    codebook_size: int = 256,
    seed: int = 16384,
    kmeans_iters: int = 8,
) -> CanonicalBasisBuildReport:
    """Compile and freeze ``born/canonical_basis_16k.bin`` and ``born/weight_manifest.json``."""
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    basis_path = out_dir / "canonical_basis_16k.bin"
    manifest_path = out_dir / "weight_manifest.json"

    catalog = build_canonical_concept_catalog()
    num_concepts = len(catalog)
    sub_dim = proj_dim // levels

    rng = np.random.default_rng(seed)
    proj_slots_u8 = rng.integers(0, proj_dim, size=(dim, 4), dtype=np.uint8)
    proj_signs_i8 = rng.choice(np.array([-1, 1], dtype=np.int8), size=(dim, 4))

    # Build 4 domain prototypes and 256 bit-packed 16,384-dim bipolar concept vectors
    domain_protos = {
        dom: _blake_bipolar(f"domain:{dom}", dim, person=b"sd-dom16")
        for dom in ("stem", "math", "code_ast", "os_a11y")
    }
    concept_packed = np.zeros((num_concepts, dim // 8), dtype=np.uint8)
    concept_proj = np.zeros((num_concepts, proj_dim), dtype=np.float32)

    for i, item in enumerate(catalog):
        raw_v = _blake_bipolar(
            f"{item['id']}|{item['label']}|{item['definition']}",
            dim,
            person=b"sd-con16",
        )
        # Mild ~14% deterministic domain tie-in: keeps cross-concept quasi-orthogonality while clustering domains
        mask_seed = hashlib.blake2b(item["id"].encode("utf-8"), digest_size=8, person=b"sd-dmask").digest()
        mrng = np.random.default_rng(int.from_bytes(mask_seed, "little"))
        share_mask = mrng.random(dim) < 0.14
        bipolar = np.where(share_mask, domain_protos[item["domain"]], raw_v).astype(np.float32)
        bits = (bipolar > 0).astype(np.uint8)
        concept_packed[i] = np.packbits(bits, bitorder="little")
        concept_proj[i] = _project_bipolar_16k(bipolar, proj_slots_u8, proj_signs_i8, proj_dim)

    # Assemble CPU calibration cloud: concepts + SEED_HIGH_DENSITY_CORPUS + compositional pairs/triples
    q_tmp = RVQ16KQuantizer(dim=dim, proj_dim=proj_dim, levels=levels, codebook_size=codebook_size, seed=seed)
    q_tmp._proj_slots = proj_slots_u8.astype(np.int32)
    q_tmp._proj_signs = proj_signs_i8.astype(np.float32)

    samples: list[np.ndarray] = [concept_proj]
    seed_vecs = np.stack(
        [q_tmp.project_text_16k(f"{e.category} {e.title} {e.content}") for e in SEED_HIGH_DENSITY_CORPUS],
        axis=0,
    ).astype(np.float32)
    samples.append(seed_vecs)
    concept_text_vecs = np.stack(
        [q_tmp.project_text_16k(f"{c['domain']} {c['label']} {c['definition']}") for c in catalog],
        axis=0,
    ).astype(np.float32)
    samples.append(concept_text_vecs)

    # Compositional superpositions representing real multi-concept thoughts / AST contexts
    n_synth = 1536
    pool = np.concatenate([concept_proj, concept_text_vecs, seed_vecs], axis=0)
    idx_a = rng.integers(0, len(pool), size=n_synth)
    idx_b = rng.integers(0, len(pool), size=n_synth)
    idx_c = rng.integers(0, len(pool), size=n_synth)
    w_a = rng.uniform(0.3, 1.0, size=(n_synth, 1)).astype(np.float32)
    w_b = rng.uniform(0.2, 0.9, size=(n_synth, 1)).astype(np.float32)
    w_c = rng.uniform(0.0, 0.7, size=(n_synth, 1)).astype(np.float32)
    combo = w_a * pool[idx_a] + w_b * pool[idx_b] + w_c * pool[idx_c]
    combo /= np.linalg.norm(combo, axis=1, keepdims=True) + 1e-6
    samples.append(combo.astype(np.float32))

    train_cloud = np.concatenate(samples, axis=0)

    # Calibrate 8 subspaces x 2 residual stages via pure-CPU k-means
    codebooks = np.zeros((levels, 2, codebook_size, sub_dim), dtype=np.float32)
    for sub in range(levels):
        slice_data = train_cloud[:, sub * sub_dim : (sub + 1) * sub_dim]
        coarse = _kmeans_subspace(slice_data, codebook_size, iters=kmeans_iters, rng=rng)
        # Assign coarse and fit residual fine stage
        c_dists = (
            np.sum(slice_data * slice_data, axis=1, keepdims=True)
            + np.sum(coarse * coarse, axis=1)[None, :]
            - 2.0 * (slice_data @ coarse.T)
        )
        c_idx = np.argmin(c_dists, axis=1)
        residuals = slice_data - coarse[c_idx]
        fine = _kmeans_subspace(residuals, codebook_size, iters=kmeans_iters, rng=rng)
        codebooks[sub, 0] = coarse
        codebooks[sub, 1] = fine

    # Serialize deterministic SDBAS16K binary
    index_json = json.dumps(catalog, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    payload = b"".join(
        [
            proj_slots_u8.tobytes(order="C"),
            proj_signs_i8.tobytes(order="C"),
            codebooks.astype("<f4").tobytes(order="C"),
            concept_packed.tobytes(order="C"),
            struct.pack("<I", len(index_json)),
            index_json,
        ]
    )
    payload_sha_bytes = hashlib.sha256(payload).digest()
    header = _CANONICAL_HEADER_STRUCT.pack(
        MAGIC_CANONICAL_BASIS,
        CANONICAL_BASIS_VERSION,
        dim,
        proj_dim,
        levels,
        codebook_size,
        num_concepts,
        payload_sha_bytes,
    )
    blob = header + payload
    if len(blob) > CANONICAL_BASIS_MAX_BYTES:
        raise ValueError(f"Compiled canonical basis exceeds 20 MB ceiling: {len(blob)} bytes")

    basis_path.write_bytes(blob)
    file_sha = hashlib.sha256(blob).hexdigest()

    # Round-trip verify & measure RVQ reconstruction cosine on the 256 canonical concept texts
    q_ver = RVQ16KQuantizer.from_canonical_basis(basis_path, expected_sha256=file_sha, mark_trained=False)
    cos_vals: list[float] = []
    for vec in np.concatenate([concept_proj, concept_text_vecs], axis=0):
        codes = q_ver.encode_vector(vec)
        rec = q_ver.decode_codes(codes)
        denom = float(np.linalg.norm(vec) * np.linalg.norm(rec)) + 1e-8
        cos_vals.append(float(np.dot(vec, rec) / denom))
    mean_cos = round(float(np.mean(cos_vals)), 5)

    manifest: dict[str, Any] = {
        "schema_version": 1,
        "architecture": "non_repetitive_learning_trinity",
        "red_lines": {
            "zero_third_party_weights": True,
            "zero_decision_regex": True,
            "zero_pixels": True,
            "zero_cloud_plaintext": True,
        },
        "canonical_basis": {
            "path": "born/canonical_basis_16k.bin",
            "format": "SDBAS16K",
            "version": CANONICAL_BASIS_VERSION,
            "committed_to_git": True,
            "size_bytes": len(blob),
            "max_bytes": CANONICAL_BASIS_MAX_BYTES,
            "sha256": file_sha,
            "payload_sha256": payload_sha_bytes.hex(),
            "dim": dim,
            "proj_dim": proj_dim,
            "levels": levels,
            "codebook_size": codebook_size,
            "num_concepts": num_concepts,
            "domains": {"stem": 64, "math": 64, "code_ast": 64, "os_a11y": 64},
            "seed": seed,
            "mean_rvq_cosine": mean_cos,
        },
        "external_shards": [
            {
                "shard_id": "memory_shard_stem_00",
                "path": "born/memory_shard_stem_00.sdmem",
                "format": "SDMEM001",
                "committed_to_git": False,
                "ingestion_mode": "one_pass_epoch_1",
                "sources": ["HuggingFaceFW/fineweb-edu", "TextbookReasoning", "OpenStax"],
                "target_virtual_slots": 1_048_576,
                "estimated_disk_gb": 1.2,
                "sha256": "",
                "status": "external_optional",
                "mirrors": ["cloudflare_r2://secdogie-shards/v1/memory_shard_stem_00.sdmem"],
            },
            {
                "shard_id": "memory_shard_math_00",
                "path": "born/memory_shard_math_00.sdmem",
                "format": "SDMEM001",
                "committed_to_git": False,
                "ingestion_mode": "one_pass_epoch_1",
                "sources": [
                    "LLM360/MegaMath",
                    "HuggingFaceTB/finemath",
                    "EleutherAI/proof-pile-2",
                    "project-numina/NuminaMath-LEAN",
                ],
                "target_virtual_slots": 1_048_576,
                "estimated_disk_gb": 1.2,
                "sha256": "",
                "status": "external_optional",
                "mirrors": ["cloudflare_r2://secdogie-shards/v1/memory_shard_math_00.sdmem"],
            },
            {
                "shard_id": "memory_shard_code_00",
                "path": "born/memory_shard_code_00.sdmem",
                "format": "SDMEM001",
                "committed_to_git": False,
                "ingestion_mode": "one_pass_epoch_1",
                "sources": ["nvidia/OpenCodeReasoning-2", "bigcode/the-stack-v2"],
                "target_virtual_slots": 1_048_576,
                "estimated_disk_gb": 1.4,
                "sha256": "",
                "status": "external_optional",
                "mirrors": ["cloudflare_r2://secdogie-shards/v1/memory_shard_code_00.sdmem"],
            },
            {
                "shard_id": "memory_shard_a11y_00",
                "path": "born/memory_shard_a11y_00.sdmem",
                "format": "SDMEM001",
                "committed_to_git": False,
                "ingestion_mode": "one_pass_epoch_1_zero_pixel",
                "sources": ["xlangai/AgentNet", "OpenGCUA", "AndroidControl", "WorkArena++"],
                "target_virtual_slots": 262_144,
                "estimated_disk_gb": 0.3,
                "sha256": "",
                "status": "external_optional",
                "mirrors": ["cloudflare_r2://secdogie-shards/v1/memory_shard_a11y_00.sdmem"],
            },
            {
                "shard_id": "peer_cold_1m",
                "path": "born/peer_cold_1m.sdnvme",
                "format": "SDNVME01",
                "committed_to_git": False,
                "ingestion_mode": "ternary_5in1_cold_slab",
                "sources": ["secdogie_local_azr_and_mupc"],
                "target_virtual_slots": 1_048_576,
                "estimated_disk_gb": 2.1,
                "sha256": "",
                "status": "external_optional",
                "mirrors": ["cloudflare_r2://secdogie-shards/v1/peer_cold_1m.sdnvme"],
            },
        ],
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    return CanonicalBasisBuildReport(
        basis_path=basis_path,
        manifest_path=manifest_path,
        size_bytes=len(blob),
        file_sha256=file_sha,
        payload_sha256=payload_sha_bytes.hex(),
        num_concepts=num_concepts,
        mean_rvq_cosine=mean_cos,
    )


def verify_weight_manifest(
    manifest_path: str | Path,
    *,
    repo_root: str | Path | None = None,
) -> dict[str, Any]:
    """Verify ``born/weight_manifest.json`` and SHA-256 of ``canonical_basis_16k.bin`` + present shards."""
    mpath = Path(manifest_path)
    root = Path(repo_root) if repo_root is not None else mpath.parent.parent
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    cb = manifest["canonical_basis"]
    basis_file = root / cb["path"]
    if not basis_file.exists():
        # Support temp output_dir where basis sits right beside manifest
        alt = mpath.parent / Path(cb["path"]).name
        if alt.exists():
            basis_file = alt
    basis = load_canonical_basis(basis_file, expected_sha256=str(cb["sha256"]))
    actual_size = basis_file.stat().st_size
    if actual_size != int(cb["size_bytes"]):
        raise ValueError(f"Canonical basis size mismatch: manifest={cb['size_bytes']}, disk={actual_size}")
    if actual_size > CANONICAL_BASIS_MAX_BYTES:
        raise ValueError(f"Canonical basis exceeds 20 MB ceiling: {actual_size}")
    if basis.payload_sha256 != str(cb["payload_sha256"]):
        raise ValueError("Canonical basis payload_sha256 mismatch against manifest")

    verified_shards: list[str] = []
    for shard in manifest.get("external_shards", []):
        expected = str(shard.get("sha256", "")).strip()
        sp = root / str(shard["path"])
        if sp.exists() and expected:
            got = hashlib.sha256(sp.read_bytes()).hexdigest()
            if got != expected:
                raise ValueError(f"Shard {shard['shard_id']} SHA-256 mismatch: expected {expected}, got {got}")
            verified_shards.append(str(shard["shard_id"]))

    return {
        "ok": True,
        "basis_path": str(basis_file),
        "basis_size_bytes": actual_size,
        "basis_sha256": basis.file_sha256,
        "num_concepts": basis.num_concepts,
        "verified_external_shards": verified_shards,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compile frozen 16K global canonical coordinate basis")
    parser.add_argument("--output-dir", default="born", help="Target directory (default: repo-root born/)")
    parser.add_argument("--seed", type=int, default=16384)
    parser.add_argument("--kmeans-iters", type=int, default=8)
    args = parser.parse_args(argv)

    rep = build_canonical_basis(args.output_dir, seed=args.seed, kmeans_iters=args.kmeans_iters)
    check = verify_weight_manifest(rep.manifest_path)
    print(
        json.dumps(
            {
                "basis_path": str(rep.basis_path),
                "manifest_path": str(rep.manifest_path),
                "size_bytes": rep.size_bytes,
                "size_mb": round(rep.size_bytes / (1024 * 1024), 4),
                "file_sha256": rep.file_sha256,
                "num_concepts": rep.num_concepts,
                "mean_rvq_cosine": rep.mean_rvq_cosine,
                "verified": check["ok"],
            },
            indent=2,
        )
    )
    return 0


__all__ = [
    "CanonicalBasisBuildReport",
    "build_canonical_basis",
    "build_canonical_concept_catalog",
    "main",
    "verify_weight_manifest",
]

if __name__ == "__main__":
    raise SystemExit(main())
