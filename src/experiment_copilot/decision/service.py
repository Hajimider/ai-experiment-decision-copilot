"""Unified diagnostic and design service consumed by both REST endpoints and Copilot tools."""

from __future__ import annotations

from typing import Literal, cast

from experiment_copilot.api.schemas import (
    Adjusted,
    AnalysisRequest,
    Checkpoint,
    DesignRequest,
    DesignResult,
    Diagnosis,
    Interval,
    Posterior,
    Sequence,
    Series,
)
from experiment_copilot.config import (
    DomainValidationError,
    NotFoundError,
    SnapshotConflictError,
)
from experiment_copilot.data.repository import ExperimentRepository, PlanRecord, SeriesPointRecord
from experiment_copilot.decision.policy import decide_action
from experiment_copilot.stats.bayes import normal_normal_posterior
from experiment_copilot.stats.design import design_experiment
from experiment_copilot.stats.msprt import msprt_sequence
from experiment_copilot.stats.multiplicity import adjust_pvalues
from experiment_copilot.stats.obf import obf_sequence
from experiment_copilot.stats.srm import check_srm
from experiment_copilot.stats.welch import welch_test


class DecisionService:
    """Single source of truth for experiment diagnostics, series queries, and pre-experiment design."""

    def __init__(self, repo: ExperimentRepository) -> None:
        self._repo = repo

    def get_series(
        self,
        batch_id: str,
        experiment_id: str,
        arm_id: str,
        metric_id: str,
        as_of_look: int,
    ) -> Series:
        if as_of_look < 1:
            raise DomainValidationError("as_of_look must be >= 1.")
        records = self._repo.get_series(batch_id, experiment_id, arm_id, metric_id, as_of_look)
        if not records:
            raise NotFoundError(
                f"No checkpoints found for ({batch_id}, {experiment_id}, {arm_id}, {metric_id}) "
                f"with look <= {as_of_look}."
            )
        all_flags: list[str] = []
        points: list[Checkpoint] = []
        for rec in records:
            for fl in rec.flags:
                if fl not in all_flags:
                    all_flags.append(fl)
            points.append(
                Checkpoint(
                    batch_id=rec.batch_id,
                    experiment_id=rec.experiment_id,
                    arm_id=rec.arm_id,
                    metric_id=rec.metric_id,
                    look=rec.look,
                    time_since_start=rec.time_since_start,
                    n_c=rec.n_c,
                    n_t=rec.n_t,
                    mean_c=rec.mean_c,
                    mean_t=rec.mean_t,
                    var_c=rec.var_c,
                    var_t=rec.var_t,
                    prev_n_c=rec.prev_n_c,
                    prev_n_t=rec.prev_n_t,
                    flags=list(rec.flags),
                )
            )
        return Series(points=points, flags=all_flags)

    def design(self, req: DesignRequest) -> DesignResult:
        out = design_experiment(
            kind=req.kind,
            baseline=req.baseline,
            sd=req.sd,
            alpha=req.alpha,
            power=req.power,
            mde=req.mde,
            n_per_arm=req.n_per_arm,
            daily_total=req.daily_total,
        )
        return DesignResult(
            n_per_arm=out.n_per_arm,
            total=out.total,
            mde=out.mde,
            days=out.days,
            assumptions=list(out.assumptions),
            inputs=req,
        )

    def _validate_plan_ownership(self, req: AnalysisRequest, plan: PlanRecord) -> None:
        if plan.batch_id != req.batch_id:
            raise SnapshotConflictError(
                f"Plan {plan.plan_id} v{plan.version} belongs to batch {plan.batch_id!r}, "
                f"not {req.batch_id!r}."
            )
        if plan.experiment_id != req.experiment_id:
            raise SnapshotConflictError(
                f"Plan {plan.plan_id} v{plan.version} belongs to experiment {plan.experiment_id!r}, "
                f"not {req.experiment_id!r}."
            )
        if plan.arm_id != req.arm_id or plan.primary_metric != req.metric_id:
            raise SnapshotConflictError(
                f"Plan {plan.plan_id} v{plan.version} targets ({plan.arm_id}, {plan.primary_metric}), "
                f"not ({req.arm_id}, {req.metric_id})."
            )

    def diagnose(self, req: AnalysisRequest) -> Diagnosis:
        """Assemble SRM, Welch, multiplicity, sequential, Bayes, and authoritative policy action."""
        self._repo.get_batch(req.batch_id)
        plan = self._repo.get_plan(req.plan_id, req.version)
        self._validate_plan_ownership(req, plan)

        # Strictly query checkpoints with look <= as_of_look (never reads future data!)
        effective_cutoff = min(req.as_of_look, plan.final_look)
        series = self._repo.get_series(
            req.batch_id,
            req.experiment_id,
            req.arm_id,
            req.metric_id,
            effective_cutoff,
        )

        flags: list[str] = []
        if req.as_of_look > plan.final_look:
            flags.append("CAPPED_AT_FINAL_LOOK")

        current_point: SeriesPointRecord | None = next(
            (p for p in reversed(series) if p.look == effective_cutoff), None
        )
        if current_point is None:
            flags.append("MISSING_CHECKPOINT")
            return Diagnosis(
                scope=cast(Literal["prospective", "retrospective"], plan.scope),
                method=cast(Literal["fixed_welch", "msprt", "obf"], plan.method),
                look=effective_cutoff,
                first_crossing=None,
                effect=None,
                srm_p=None,
                welch_p=None,
                ci=None,
                adjusted=Adjusted(bh=None, holm=None),
                sequence=Sequence(p_av=None, z=None, boundary=None),
                bayes=Posterior(probability=None, interval=None),
                flags=flags,
                action="BLOCK",
                reason_code="MISSING_CHECKPOINT",
                review_only=(plan.scope == "retrospective"),
            )

        # Preserve non-blocking series anomaly flags (e.g. SAMPLE_ROLLBACK)
        for fl in current_point.flags:
            if fl not in flags:
                flags.append(fl)

        # 1. SRM check on deduplicated arm counts at effective_cutoff
        arm_count = self._repo.get_arm_count(
            req.batch_id, req.experiment_id, req.arm_id, effective_cutoff
        )
        allocation_applicable = bool(plan.parameters.get("allocation_applicable", True))
        if arm_count is None:
            srm_res = check_srm(
                current_point.n_c,
                current_point.n_t,
                alpha_srm=plan.alpha_srm,
                count_conflict=False,
                allocation_applicable=allocation_applicable,
            )
        else:
            if arm_count.count_conflict:
                flags.append("COUNT_CONFLICT")
            srm_res = check_srm(
                arm_count.n_c,
                arm_count.n_t,
                alpha_srm=plan.alpha_srm,
                count_conflict=arm_count.count_conflict,
                allocation_applicable=allocation_applicable,
            )

        if srm_res.status == "SRM_FAIL":
            flags.append("SRM_FAIL")
        elif srm_res.status == "SRM_UNKNOWN":
            flags.append("SRM_UNKNOWN")
            if srm_res.reason and srm_res.reason not in flags:
                flags.append(srm_res.reason)

        # 2. Primary Welch test at effective_cutoff
        welch_res = welch_test(
            current_point.n_c,
            current_point.mean_c,
            current_point.var_c,
            current_point.n_t,
            current_point.mean_t,
            current_point.var_t,
            alpha=plan.alpha,
        )
        for fl in welch_res.flags:
            if fl not in flags:
                flags.append(fl)

        # 3. Family-wise multiplicity adjustment (BH-FDR & Holm-Bonferroni) for fixed horizon
        bh_val: float | None = None
        holm_val: float | None = None
        if plan.method == "fixed_welch":
            family_members = list(plan.family) or [
                {"arm_id": plan.arm_id, "metric_id": plan.primary_metric}
            ]
            family_points = self._repo.get_family_points_at_look(
                req.batch_id, req.experiment_id, family_members, effective_cutoff
            )
            raw_ps: list[float | None] = []
            primary_idx = -1
            for idx, member in enumerate(family_members):
                key = (member["arm_id"], member["metric_id"])
                if key == (plan.arm_id, plan.primary_metric):
                    primary_idx = idx
                pt = family_points.get(key)
                if pt is None:
                    raw_ps.append(None)
                else:
                    w = welch_test(
                        pt.n_c,
                        pt.mean_c,
                        pt.var_c,
                        pt.n_t,
                        pt.mean_t,
                        pt.var_t,
                        alpha=plan.alpha,
                    )
                    raw_ps.append(w.p_value if w.testable else None)
            if primary_idx == -1:
                family_members.append({"arm_id": plan.arm_id, "metric_id": plan.primary_metric})
                raw_ps.append(welch_res.p_value if welch_res.testable else None)
                primary_idx = len(raw_ps) - 1

            mult_res = adjust_pvalues(raw_ps)
            bh_val = mult_res.bh[primary_idx]
            holm_val = mult_res.holm[primary_idx]

        # 4. Sequential evaluation (mSPRT or OBF) strictly using look <= effective_cutoff
        first_crossing: int | None = None
        seq_p_av: float | None = None
        seq_z: float | None = None
        seq_boundary: float | None = None
        approximate = False

        decision_effect = welch_res.effect
        decision_variance = welch_res.variance

        if plan.method == "msprt":
            tau_sq = float(plan.parameters.get("tau_sq", 0.0025))
            known_variance = bool(plan.parameters.get("known_variance", False))
            planned_var = plan.parameters.get("planned_var")
            if known_variance and planned_var is not None:
                pv = float(planned_var)
                looks_seq = [p.look for p in series]
                effs_seq = [p.mean_t - p.mean_c for p in series]
                vars_seq = [
                    (pv * (1.0 / p.n_c + 1.0 / p.n_t)) if (p.n_c >= 2 and p.n_t >= 2) else None
                    for p in series
                ]
            else:
                known_variance = False
                looks_seq = []
                effs_seq = []
                vars_seq = []
                for p in series:
                    w_pt = welch_test(
                        p.n_c, p.mean_c, p.var_c, p.n_t, p.mean_t, p.var_t, alpha=plan.alpha
                    )
                    looks_seq.append(p.look)
                    effs_seq.append(w_pt.effect if w_pt.testable else None)
                    vars_seq.append(w_pt.variance if w_pt.testable else None)

            msprt_res = msprt_sequence(
                looks_seq,
                effs_seq,
                vars_seq,
                tau_sq=tau_sq,
                alpha=plan.alpha,
                known_variance=known_variance,
            )
            approximate = msprt_res.approximate
            for fl in msprt_res.flags:
                if fl not in flags:
                    flags.append(fl)
            first_crossing = msprt_res.first_crossing
            if first_crossing is not None:
                # Lock decision card to the first valid crossing!
                seq_p_av = msprt_res.crossing_p_av
                seq_z = msprt_res.crossing_z
                decision_effect = msprt_res.crossing_effect
                cross_pt = next((pt for pt in msprt_res.points if pt.look == first_crossing), None)
                if cross_pt is not None and cross_pt.variance is not None:
                    decision_variance = cross_pt.variance
                if effective_cutoff > first_crossing:
                    flags.append("LOCKED_AT_FIRST_CROSSING")
            else:
                seq_p_av = msprt_res.latest_p_av
                seq_z = msprt_res.latest_z

        elif plan.method == "obf":
            planned_looks = [int(x) for x in plan.parameters.get("planned_looks", [])]
            info_fractions = [float(x) for x in plan.parameters.get("info_fractions", [])]
            observed_map: dict[int, tuple[float | None, float | None]] = {}
            for p in series:
                w_pt = welch_test(
                    p.n_c, p.mean_c, p.var_c, p.n_t, p.mean_t, p.var_t, alpha=plan.alpha
                )
                observed_map[p.look] = (
                    (w_pt.effect, w_pt.variance) if w_pt.testable else (None, None)
                )

            obf_res = obf_sequence(
                planned_looks,
                info_fractions,
                observed_map,
                effective_cutoff,
                alpha=plan.alpha,
            )
            for fl in obf_res.flags:
                if fl not in flags:
                    flags.append(fl)
            first_crossing = obf_res.first_crossing
            if first_crossing is not None:
                seq_z = obf_res.crossing_z
                seq_boundary = obf_res.crossing_boundary
                decision_effect = obf_res.crossing_effect
                cross_pt = next((pt for pt in obf_res.points if pt.look == first_crossing), None)
                if cross_pt is not None and cross_pt.information is not None and cross_pt.information > 0:
                    decision_variance = 1.0 / cross_pt.information
                if effective_cutoff > first_crossing:
                    flags.append("LOCKED_AT_FIRST_CROSSING")
            else:
                seq_z = obf_res.latest_z
                seq_boundary = obf_res.latest_boundary

        # 5. Conjugate Normal-Normal Bayesian posterior (auxiliary evidence only)
        prior_mean = float(plan.parameters.get("prior_mean", 0.0))
        prior_sd = float(plan.parameters.get("prior_sd", 0.05))
        bayes_res = normal_normal_posterior(
            decision_effect,
            decision_variance,
            direction=plan.direction,
            delta_min=plan.delta_min,
            prior_mean=prior_mean,
            prior_sd=prior_sd,
            credible_level=0.95,
        )

        # 6. Authoritative decision policy
        policy = decide_action(
            scope=plan.scope,
            method=plan.method,
            look=effective_cutoff,
            final_look=plan.final_look,
            direction=plan.direction,
            delta_min=plan.delta_min,
            alpha=plan.alpha,
            effect=decision_effect,
            p_holm=holm_val,
            p_av=seq_p_av,
            z_stat=seq_z,
            boundary=seq_boundary,
            first_crossing=first_crossing,
            flags=flags,
            approximate=approximate,
        )
        for fl in policy.extra_flags:
            if fl not in flags:
                flags.append(fl)

        ci_model = (
            Interval(low=welch_res.ci_low, high=welch_res.ci_high)
            if welch_res.testable
            else None
        )
        bayes_interval = (
            Interval(low=bayes_res.ci_low, high=bayes_res.ci_high)
            if bayes_res.ci_low is not None and bayes_res.ci_high is not None
            else None
        )

        return Diagnosis(
            scope=cast(Literal["prospective", "retrospective"], plan.scope),
            method=cast(Literal["fixed_welch", "msprt", "obf"], plan.method),
            look=effective_cutoff,
            first_crossing=first_crossing,
            effect=decision_effect,
            srm_p=srm_res.p_value,
            welch_p=welch_res.p_value,
            ci=ci_model,
            adjusted=Adjusted(bh=bh_val, holm=holm_val),
            sequence=Sequence(p_av=seq_p_av, z=seq_z, boundary=seq_boundary),
            bayes=Posterior(probability=bayes_res.probability, interval=bayes_interval),
            flags=flags,
            action=policy.action,
            reason_code=policy.reason_code,
            review_only=policy.review_only,
        )
