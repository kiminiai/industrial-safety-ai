from datetime import date
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator, field_validator

Short = Annotated[str, Field(min_length=1, max_length=300)]
Text = Annotated[str, Field(min_length=1, max_length=10000)]
OptionalText = Annotated[str, Field(max_length=10000)] | None
Identifier = Annotated[str, Field(min_length=1, max_length=120)]

class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True, allow_inf_nan=False)

class SiteInput(StrictModel):
    name: Short
    location: Annotated[str, Field(max_length=500)] | None = None

class SiteUpdate(SiteInput):
    expected_name: Short
    expected_location: Annotated[str, Field(max_length=500)] | None

class MeasureImplementation(StrictModel):
    status: Literal['unconfirmed', 'not_started', 'in_progress', 'implemented'] = 'unconfirmed'
    confirmed_by: Short | None = None
    confirmed_on: date | None = None
    note: OptionalText = None

    @model_validator(mode='after')
    def require_explicit_confirmation(self):
        if self.status == 'implemented':
            if not self.confirmed_by or self.confirmed_on is None:
                raise ValueError('Implemented measures require a user-entered confirmer and date.')
        elif self.confirmed_by is not None or self.confirmed_on is not None:
            raise ValueError('Only an implemented measure can have completion confirmation fields.')
        return self

class MeasureInput(StrictModel):
    text: Text
    implementation: MeasureImplementation | None = None

class RiskItemInput(StrictModel):
    risk_item_id: Identifier | None = None
    catalog_id: Identifier | None = None
    origin_run_id: Identifier | None = None
    hazard: Text
    current_measures: OptionalText = None
    current_measure_items: list[Annotated[str, Field(min_length=1, max_length=1000)]] | None = Field(default=None, max_length=30)
    current_risk_level: Annotated[str, Field(max_length=80)] | None = None
    expected_risk_level: Annotated[str, Field(max_length=80)] | None = None
    assignee_name: Annotated[str, Field(max_length=100)] | None = None
    assignee_department: Annotated[str, Field(max_length=150)] | None = None
    due_date: date | None = None
    completed_date: date | None = None
    measures: list[MeasureInput] = Field(default_factory=list, max_length=30)

    @model_validator(mode='after')
    def current_list_matches_text(self):
        if self.current_measure_items is not None:
            rendered = '\n'.join(self.current_measure_items)
            if len(rendered) > 10000 or len(set(self.current_measure_items)) != len(self.current_measure_items):
                raise ValueError('Current measure items must be unique and fit the existing text limit.')
            if self.current_measures is not None and self.current_measures != rendered:
                raise ValueError('current_measures must match the joined current_measure_items when both are supplied.')
        return self

class TaskInput(StrictModel):
    task_id: Identifier | None = None
    name: Short
    description: Annotated[str, Field(max_length=10000)] = ''
    conditions: Annotated[str, Field(max_length=5000)] = ''
    risk_items: list[RiskItemInput] = Field(default_factory=list, max_length=100)

class AssessmentInput(StrictModel):
    site_id: Identifier
    title: Short
    assessment_date: date | None = None
    author_name: Annotated[str, Field(max_length=100)] | None = None
    document_state: Literal['draft', 'saved'] = 'draft'
    tasks: list[TaskInput] = Field(default_factory=list, max_length=30)

    @model_validator(mode='after')
    def bound_aggregate_and_unique_ids(self):
        if sum(len(t.risk_items) for t in self.tasks)>300:
            raise ValueError('A single assessment supports at most 300 risk items.')
        for ids in ([t.task_id for t in self.tasks if t.task_id],
                    [r.risk_item_id for t in self.tasks for r in t.risk_items if r.risk_item_id]):
            if len(ids)!=len(set(ids)):
                raise ValueError('Duplicate task/risk item IDs are not allowed.')
        return self

class AssessmentUpdate(AssessmentInput):
    expected_version: int = Field(ge=1)

class DraftRequest(StrictModel):
    work_text: Text
    chunk_ids: list[Identifier] = Field(default_factory=list, max_length=10)

class GroundedCandidate(StrictModel):
    hazard: Text
    suggested_current_measures: OptionalText = None
    proposed_reduction_measures: list[Text] = Field(default_factory=list, max_length=20)
    citation_chunk_ids: list[Identifier] = Field(min_length=1, max_length=10)

    @field_validator('proposed_reduction_measures')
    @classmethod
    def unique_proposals(cls,values):
        # Deduplicate only inside this hazard. Keep first wording/order and all
        # citations; do not merge similar-but-distinct or cross-hazard actions.
        seen=set();result=[]
        for value in values:
            key=' '.join(value.split())
            if key not in seen:
                seen.add(key);result.append(value)
        return result

class GeneratedDraft(StrictModel):
    candidates: list[GroundedCandidate] = Field(min_length=0, max_length=30)
