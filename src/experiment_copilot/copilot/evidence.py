"""RFC 6901 JSON Pointer Evidence Registry, Canonical Formatter, and Anti-Hallucination Verifier."""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from experiment_copilot.api.schemas import Evidence
from experiment_copilot.config import EvidenceVerificationError
from experiment_copilot.copilot.tools import ToolEnvelope

INTEGER_UNITS: frozenset[str] = frozenset({"count", "look", "days"})
_P_TINY_THRESHOLD = Decimal("0.000001")


def resolve_json_pointer(document: Any, pointer: str) -> Any:
    """Resolve an RFC 6901 JSON Pointer (e.g., '/adjusted/holm') strictly."""
    if not pointer.startswith("/"):
        raise EvidenceVerificationError(f"Invalid JSON Pointer (must start with '/'): {pointer!r}")
    parts = [p.replace("~1", "/").replace("~0", "~") for p in pointer.split("/")[1:]]
    current: Any = document
    for part in parts:
        if isinstance(current, dict) and part in current:
            current = current[part]
        elif isinstance(current, list):
            try:
                idx = int(part)
                current = current[idx]
            except (ValueError, IndexError) as exc:
                raise EvidenceVerificationError(
                    f"JSON Pointer index lookup failed at {pointer!r}."
                ) from exc
        else:
            raise EvidenceVerificationError(f"JSON Pointer not found in payload: {pointer!r}")
    return current


def _to_decimal(val: int | float | Decimal) -> Decimal:
    if isinstance(val, Decimal):
        return val
    if isinstance(val, bool):
        raise EvidenceVerificationError("Boolean cannot be formatted as numeric evidence.")
    if isinstance(val, int):
        return Decimal(val)
    if not math.isfinite(float(val)):
        raise EvidenceVerificationError("Non-finite float cannot be formatted as evidence.")
    return Decimal(str(val))


def format_evidence_value(raw: int | float | Decimal, unit: str) -> str:
    """Canonical Decimal half-up formatter required by architecture_spec.md Section 5.7.

    - p_value: 6 decimal places; strictly positive < 0.000001 displays '<0.000001'.
    - proportion_pp: percentage points (raw * 100), 2 decimal places + ' pp'.
    - probability: percentage (raw * 100), 2 decimal places + '%'.
    - count / look / days: exact integer.
    - effect: 6 decimal places.
    - z_score / boundary: 4 decimal places.
    """
    dec = _to_decimal(raw)
    if unit == "p_value":
        if dec > Decimal("0") and dec < _P_TINY_THRESHOLD:
            return "<0.000001"
        return str(dec.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP))
    if unit == "proportion_pp":
        pp = (dec * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return f"{pp} pp"
    if unit == "probability":
        pct = (dec * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return f"{pct}%"
    if unit in INTEGER_UNITS:
        if dec != dec.to_integral_value():
            raise EvidenceVerificationError(f"Integer unit {unit!r} received non-integer {dec}.")
        return str(int(dec))
    if unit in ("z_score", "boundary"):
        return str(dec.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))
    if unit == "effect":
        return str(dec.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP))
    raise EvidenceVerificationError(f"Unsupported evidence unit: {unit!r}")


def required_evidence_paths(envelope: ToolEnvelope) -> tuple[str, ...]:
    """Determine mandatory JSON Pointer paths based on tool output, action, reason_code, and method."""
    payload = envelope.payload
    if envelope.tool_name == "plan_experiment":
        paths = ["/n_per_arm", "/total", "/mde"]
        if payload.get("days") is not None:
            paths.append("/days")
        return tuple(paths)

    # diagnose_experiment
    action = payload.get("action")
    reason_code = payload.get("reason_code")
    method = payload.get("method")
    paths = ["/look"]

    if action == "BLOCK":
        if reason_code == "SRM_FAIL" and payload.get("srm_p") is not None:
            paths.append("/srm_p")
        return tuple(paths)

    # Non-blocked diagnosis always has SRM pass p-value and primary effect
    if payload.get("srm_p") is not None:
        paths.append("/srm_p")
    if payload.get("effect") is not None:
        paths.append("/effect")

    if method == "fixed_welch":
        if payload.get("welch_p") is not None:
            paths.append("/welch_p")
        if payload.get("adjusted", {}).get("holm") is not None:
            paths.append("/adjusted/holm")
        if payload.get("adjusted", {}).get("bh") is not None:
            paths.append("/adjusted/bh")
    elif method == "msprt":
        if payload.get("sequence", {}).get("p_av") is not None:
            paths.append("/sequence/p_av")
        if payload.get("first_crossing") is not None:
            paths.append("/first_crossing")
    elif method == "obf":
        if payload.get("sequence", {}).get("z") is not None:
            paths.append("/sequence/z")
        if payload.get("sequence", {}).get("boundary") is not None:
            paths.append("/sequence/boundary")
        if payload.get("first_crossing") is not None:
            paths.append("/first_crossing")

    if payload.get("ci") is not None:
        if payload["ci"].get("low") is not None:
            paths.append("/ci/low")
        if payload["ci"].get("high") is not None:
            paths.append("/ci/high")

    if payload.get("bayes", {}).get("probability") is not None:
        paths.append("/bayes/probability")

    return tuple(dict.fromkeys(paths))


def build_verified_evidence(
    envelope: ToolEnvelope,
    paths: Sequence[str] | None = None,
) -> list[Evidence]:
    """Extract canonical Evidence objects directly from an authoritative ToolEnvelope."""
    selected = tuple(dict.fromkeys(paths)) if paths is not None else required_evidence_paths(envelope)
    evidence_list: list[Evidence] = []
    for path in selected:
        if path not in envelope.units:
            raise EvidenceVerificationError(f"Unregistered evidence path: {path!r}")
        raw_val = resolve_json_pointer(envelope.payload, path)
        if raw_val is None:
            raise EvidenceVerificationError(
                f"Evidence path {path!r} resolved to null; null values must never be rendered as zero."
            )
        unit = envelope.units[path]
        dec_val = _to_decimal(raw_val)
        display = format_evidence_value(dec_val, unit)
        evidence_list.append(
            Evidence(
                call_id=envelope.call_id,
                path=path,
                unit=unit,
                raw=dec_val,
                display=display,
            )
        )
    return evidence_list


def compute_evidence_digest(evidence: Sequence[Evidence]) -> str:
    """Compute SHA-256 digest of the verified evidence array for audit storage."""
    serialized = [
        {
            "call_id": ev.call_id,
            "path": ev.path,
            "unit": ev.unit,
            "raw": str(ev.raw),
            "display": ev.display,
        }
        for ev in evidence
    ]
    blob = json.dumps(serialized, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


class EvidenceVerifier:
    """Strict server-side verifier rejecting tampered, missing, mismatched, or misformatted evidence."""

    def verify_card(
        self,
        *,
        envelopes: dict[str, ToolEnvelope],
        primary_envelope: ToolEnvelope,
        proposed_action: str,
        proposed_reason_code: str,
        proposed_scope: str,
        proposed_review_only: bool,
        evidence: Sequence[Evidence],
    ) -> str:
        """Verify card claims and every Evidence item against authoritative tool envelopes.

        Returns SHA-256 evidence digest on success; raises EvidenceVerificationError on any failure.
        """
        payload = primary_envelope.payload
        if primary_envelope.tool_name == "diagnose_experiment":
            expected_action = str(payload["action"])
            expected_reason = str(payload["reason_code"])
            expected_scope = str(payload["scope"])
            expected_review_only = bool(payload["review_only"])
        else:
            expected_action = "PLAN"
            expected_reason = "DESIGN_COMPUTED"
            expected_scope = "design"
            expected_review_only = False

        if proposed_action != expected_action:
            raise EvidenceVerificationError(
                f"Action mismatch: proposed {proposed_action!r}, authoritative {expected_action!r}."
            )
        if proposed_reason_code != expected_reason:
            raise EvidenceVerificationError(
                f"Reason code mismatch: proposed {proposed_reason_code!r}, "
                f"authoritative {expected_reason!r}."
            )
        if proposed_scope != expected_scope:
            raise EvidenceVerificationError(
                f"Scope mismatch: proposed {proposed_scope!r}, authoritative {expected_scope!r}."
            )
        if proposed_review_only != expected_review_only:
            raise EvidenceVerificationError(
                f"review_only mismatch: proposed {proposed_review_only!r}, "
                f"authoritative {expected_review_only!r}."
            )

        required_paths = set(required_evidence_paths(primary_envelope))
        seen_paths: set[str] = set()

        for item in evidence:
            env = envelopes.get(item.call_id)
            if env is None:
                raise EvidenceVerificationError(
                    f"Evidence references unknown or foreign call_id: {item.call_id!r}."
                )
            if item.path not in env.units:
                raise EvidenceVerificationError(
                    f"Evidence references unapproved path: {item.path!r}."
                )
            expected_unit = env.units[item.path]
            if item.unit != expected_unit:
                raise EvidenceVerificationError(
                    f"Unit mismatch at {item.path!r}: got {item.unit!r}, expected {expected_unit!r}."
                )

            actual_val = resolve_json_pointer(env.payload, item.path)
            if actual_val is None:
                raise EvidenceVerificationError(
                    f"Null payload value at {item.path!r} cannot be claimed as numeric evidence."
                )

            if expected_unit in INTEGER_UNITS:
                if not isinstance(actual_val, int) or isinstance(actual_val, bool):
                    raise EvidenceVerificationError(
                        f"Expected integer at {item.path!r}, got {type(actual_val).__name__}."
                    )
                if item.raw != Decimal(actual_val):
                    raise EvidenceVerificationError(
                        f"Integer mismatch at {item.path!r}: claimed {item.raw}, actual {actual_val}."
                    )
            else:
                actual_f = float(actual_val)
                claimed_f = float(item.raw)
                if not (math.isfinite(actual_f) and math.isfinite(claimed_f)):
                    raise EvidenceVerificationError(f"Non-finite number at {item.path!r}.")
                tol = 1e-10 * max(1.0, abs(actual_f))
                if abs(claimed_f - actual_f) > tol:
                    raise EvidenceVerificationError(
                        f"Numeric tampering detected at {item.path!r}: "
                        f"claimed {claimed_f}, actual {actual_f} (tol={tol})."
                    )

            canonical_display = format_evidence_value(actual_val, expected_unit)
            if item.display != canonical_display:
                raise EvidenceVerificationError(
                    f"Display formatting mismatch at {item.path!r}: "
                    f"got {item.display!r}, expected {canonical_display!r}."
                )

            if item.call_id == primary_envelope.call_id:
                seen_paths.add(item.path)

        missing = sorted(required_paths - seen_paths)
        if missing:
            raise EvidenceVerificationError(f"Missing required evidence paths: {missing}")

        return compute_evidence_digest(evidence)
