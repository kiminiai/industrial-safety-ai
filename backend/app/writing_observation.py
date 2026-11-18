"""Six disjoint, explicitly reported activities; never infer attention from clicks."""
from typing import Annotated, Literal

from pydantic import Field, model_validator

from .kpi_measurement import Code, MeasurementPacket, WritingTrial, calculate
from .models import StrictModel

VERSION = 'writing-observation-v1'
ACTIVITIES = ('condition_input', 'source_search', 'draft_writing',
              'evidence_check', 'review', 'revision')
Activity = Literal['condition_input', 'source_search', 'draft_writing',
                   'evidence_check', 'review', 'revision']
Millis = Annotated[int, Field(strict=True, ge=0, le=4102444800999)]


class Segment(StrictModel):
    state: Literal['active', 'waiting', 'inactive']
    activity: Activity | None = None
    started_at_ms: Millis
    ended_at_ms: Millis

    @model_validator(mode='after')
    def valid(self):
        if self.ended_at_ms <= self.started_at_ms:
            raise ValueError('A segment must have positive duration.')
        if (self.state == 'active') != (self.activity is not None):
            raise ValueError('Only active segments need one activity.')
        return self


class WritingObservation(StrictModel):
    participant_id: Code
    observer_id: Code
    evidence_id: Code
    observation_method: Literal['manual_observation', 'screen_recording']
    method_label: Code
    trial: WritingTrial
    started_at_ms: Millis
    ended_at_ms: Millis
    coverage_complete: bool = Field(strict=True)
    activities_reviewed: Annotated[list[Activity], Field(max_length=6)] = Field(default_factory=list)
    segments: Annotated[list[Segment], Field(min_length=1, max_length=500)]

    @model_validator(mode='after')
    def timeline(self):
        if self.trial.activity_seconds is not None:
            raise ValueError('Activity totals must be derived from observations, not supplied.')
        if not 0 < self.ended_at_ms-self.started_at_ms <= 86400000:
            raise ValueError('A trial must last at most 24 hours.')
        if len(set(self.activities_reviewed)) != len(self.activities_reviewed):
            raise ValueError('Reviewed activities must be distinct.')
        previous = self.started_at_ms
        for segment in self.segments:
            if segment.started_at_ms < previous or segment.ended_at_ms > self.ended_at_ms:
                raise ValueError('Segments overlap, are unordered, or exceed the trial.')
            previous = segment.ended_at_ms
        return self


class ObservationBatch(StrictModel):
    protocol_version: Code
    cohort: Literal['verification', 'internal-roleplay', 'unclassified']
    as_of: Annotated[int, Field(strict=True, ge=0, le=4102444800)]
    records: Annotated[list[WritingObservation], Field(min_length=1, max_length=200)]

    @model_validator(mode='after')
    def identities(self):
        owners = {}
        windows = {}
        for record in self.records:
            if record.ended_at_ms > self.as_of*1000:
                raise ValueError('Observation exceeds the measurement cutoff.')
            owner = owners.setdefault(record.trial.pair_id, record.participant_id)
            if owner != record.participant_id:
                raise ValueError('One comparison pair cannot mix participants.')
            windows.setdefault(record.participant_id, []).append((record.started_at_ms, record.ended_at_ms))
        for periods in windows.values():
            periods.sort()
            if any(right[0] < left[1] for left, right in zip(periods, periods[1:])):
                raise ValueError('One participant cannot perform overlapping trials.')
        # Reuse the calculator's duplicate trial/pair protections.
        MeasurementPacket(protocol_version=self.protocol_version, cohort=self.cohort,
                          as_of=self.as_of, trials=[record.trial for record in self.records])
        return self


def summarize(record):
    values = {name: 0 for name in ACTIVITIES}
    waiting = inactive = 0
    end = record.started_at_ms
    contiguous = True
    for segment in record.segments:
        contiguous = contiguous and segment.started_at_ms == end
        duration = segment.ended_at_ms-segment.started_at_ms
        if segment.state == 'active':
            values[segment.activity] += duration
        elif segment.state == 'waiting':
            waiting += duration
        else:
            inactive += duration
        end = segment.ended_at_ms
    contiguous = contiguous and end == record.ended_at_ms
    reasons = []
    if not record.coverage_complete:
        reasons.append('coverage_not_confirmed')
    if not contiguous:
        reasons.append('unobserved_time_gaps')
    if set(record.activities_reviewed) != set(ACTIVITIES):
        reasons.append('six_activities_not_reviewed')
    if record.trial.outcome != 'completed':
        reasons.append('trial_not_completed')
    seconds = [values[name]/1000 for name in ACTIVITIES] if not reasons else None
    trial = record.trial.model_copy(update={'activity_seconds': seconds})
    elapsed = record.ended_at_ms-record.started_at_ms
    observed = sum(values.values())+waiting+inactive
    return trial, dict(trial_id=trial.trial_id, participant_id=record.participant_id,
        observer_id=record.observer_id, evidence_id=record.evidence_id,
        observation_method=record.observation_method, method_label=record.method_label,
        activity_order=list(ACTIVITIES), observed_activity_ms=values,
        elapsed_ms=elapsed, waiting_ms=waiting, inactive_ms=inactive,
        unobserved_ms=elapsed-observed, activity_seconds=seconds,
        measurement_status='measured' if seconds is not None else 'unmeasured',
        unmeasured_reasons=reasons, server_observed_attention=False,
        assessment_reference_verified=False, safety_assessed=False)


def prepare(batch: ObservationBatch):
    trials, observations = [], []
    for record in batch.records:
        trial, detail = summarize(record)
        trials.append(trial)
        observations.append(detail)
    packet = MeasurementPacket(protocol_version=batch.protocol_version, cohort=batch.cohort,
                               as_of=batch.as_of, trials=trials)
    return dict(contract_version=VERSION, participant_count=len({r.participant_id for r in batch.records}),
                observation_count=len(observations), observations=observations,
                packet=packet.model_dump(mode='json'), report=calculate(packet),
                evidence_type='reported_observation_not_server_verified', field_effect_proven=False)
