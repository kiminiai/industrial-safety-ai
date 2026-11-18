from scripts.check_tbm_input_contract import verify
from test_tbm_preparations import env


def test_checker_exercises_real_repository_contract_with_synthetic_inputs(env):
    client, _, _, _ = env
    proof = verify(client, {}, 'offline-synthetic')
    assert proof['passed'] and proof['invalid_inputs_rejected'] == 21
    assert proof['immutable_versions_verified'] == 2
    assert not proof['existing_documents_modified'] and not proof['model_invoked']
