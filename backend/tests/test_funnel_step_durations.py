from app.kpi_funnel import summarize_funnel
from test_kpi_funnel import journey


def timed(index, kind='step_enter', **changes):
    return journey(index, 'task_input', kind, step_visit_id='visit-main',
                   elapsed_ms=index*100, active_ms=index*20, wait_ms=index*10, **changes)


def test_means_use_last_cumulative_visit_then_sum_revisits_per_attempt():
    rows = [timed(1), timed(2, 'step_progress'),
            {**timed(3), 'step_visit_id': 'revisit', 'elapsed_ms': 1000, 'active_ms': 100, 'wait_ms': 300},
            {**timed(1), 'attempt_id': 'second', 'elapsed_ms': 800, 'active_ms': 200, 'wait_ms': 100}]
    step = summarize_funnel(rows)['cohorts'][0]['steps'][0]
    # Attempt one: elapsed1200/active140/wait320. Attempt two: 800/200/100.
    assert step['mean_reported_elapsed_ms'] == 1000
    assert step['mean_reported_nonwaiting_active_ms'] == 170
    assert step['mean_reported_wait_ms'] == 210
    assert step['median_reported_nonwaiting_active_ms'] == 170
    assert summarize_funnel(rows) == summarize_funnel(list(reversed(rows)))


def test_unreached_stages_are_null_and_same_attempt_ids_across_actors_are_distinct():
    rows = [timed(1), {**timed(1), 'user_id': 'another-actor', 'active_ms': 40}]
    steps = summarize_funnel(rows)['cohorts'][0]['steps']
    assert steps[0]['reached_attempts'] == 2
    assert steps[0]['mean_reported_nonwaiting_active_ms'] == 30
    for step in steps[1:]:
        assert step['mean_reported_elapsed_ms'] is None
        assert step['mean_reported_nonwaiting_active_ms'] is None
        assert step['mean_reported_wait_ms'] is None


def test_wait_is_not_subtracted_again_and_zero_is_observed_zero():
    rows = [timed(1), {**timed(2, 'step_progress'), 'elapsed_ms': 1000, 'active_ms': 0, 'wait_ms': 500}]
    step = summarize_funnel(rows)['cohorts'][0]['steps'][0]
    assert step['mean_reported_elapsed_ms'] == 1000
    assert step['mean_reported_nonwaiting_active_ms'] == 0
    assert step['mean_reported_wait_ms'] == 500


def test_early_unordered_stage_time_not_added_to_ordered_path():
    rows = [journey(1, 'hazard_search', elapsed_ms=9000, wait_ms=8000),
            timed(2), journey(3, 'hazard_search', elapsed_ms=100, active_ms=20, wait_ms=10)]
    step = summarize_funnel(rows)['cohorts'][0]['steps'][1]
    assert step['mean_reported_elapsed_ms'] == 100
    assert step['mean_reported_wait_ms'] == 10
