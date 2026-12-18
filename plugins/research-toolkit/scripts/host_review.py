"""Compatibility exports for version-bound host review.

Keep the original function objects, including assignment's profiling identity.
Selection, file validation and result submission resolve their hooks here at
call time so callers can continue instrumenting the public entry point.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from contextlib import nullcontext
from copy import deepcopy
from pathlib import Path

from task_snapshot import current_snapshot
from task_storage import digest, load, nonempty, parse_json_object, raw_sha256, safe_path, save, save_text, write_bytes
from research_guidance import normalize_language
from task_context import current_work, task_inputs, research_outputs, prepare_work
from run_observation import now
from section_graph import compute_revision_delta, line_changes as report_changes, report_alias
import review_layers as layers

from review_plan import (
    CONTRACT4_GROUPS, DIMENSIONS, GENERATED_REGISTRIES, NATIVE_CONTRACTS, PRE_BE49E6B_METHODS,
    REVIEW_GROUPS, SAMPLING, SAMPLING_ZH, V340_METHODS, V4_EN_METHODS, V4_ZH_METHODS,
    append, blind_input, check_layered_plan, current_plan, frozen, historical_methods, history,
    history_activity, input_changes, layered_plan, methods, packet_for, prior_final_for_correction,
    producers, reference, required_findings, retained_plan_path, revision_context, revision_fallbacks,
    run_prefix, section_changes,
)
from review_assignment import (
    retained_wire, response_template, response_schema,
    assessment_steps, assignment, audit_response_template, audit_scaffold, current_findings,
    effective_audit, expand_assignment, final_result, load_assignment, next_slots,
    pending_audit_template, response_text, result_key, retained_result,
)
from review_validation import (
    InvalidReviewResponse, _checked_files, _inspect, _plan_check, _selected_results, accept_result,
    check_samples, checked_files, decision_map, inspect, selected_results, validate_result,
    validate_verification_requests,
)
from review_execution import (
    ConfiguredJob, check_configured_binding, configured_response_check, retain_backend_result,
    review, run_configured,
)
