from scripts import supervise_public_demo as service


def test_ready_existing_demo_is_adopted_without_restarting(monkeypatch):
    monkeypatch.setattr(service, 'get_health', lambda port: port == 8090)
    proxy = []
    monkeypatch.setattr(service, 'enable_public_proxy', lambda c: proxy.append(10000) or True)
    monkeypatch.setattr(service, 'start_child', lambda c: (_ for _ in ()).throw(AssertionError('must not restart')))
    state = {}
    assert service.step({}, state) == 'serving'
    assert service.step({}, state) == 'serving' and proxy == [10000]


def test_model_startup_order_is_respected(monkeypatch):
    monkeypatch.setattr(service, 'get_health', lambda port: False)
    monkeypatch.setattr(service, 'start_child', lambda c: (_ for _ in ()).throw(AssertionError('models not ready')))
    assert service.step({}, {}) == 'waiting_models'


def test_not_ready_does_not_restart_live_process(monkeypatch, tmp_path):
    monkeypatch.setattr(service, 'get_health', lambda port: port != 8090)
    monkeypatch.setattr(service, 'recorded_process_alive', lambda p: True)
    monkeypatch.setattr(service, 'listener_present', lambda: False)
    monkeypatch.setattr(service, 'start_child', lambda c: (_ for _ in ()).throw(AssertionError('must not restart live process')))
    assert service.step({'output': tmp_path}, {}) == 'existing_process_not_ready'


def test_missing_demo_starts_once_then_waits_for_same_live_child(monkeypatch, tmp_path):
    monkeypatch.setattr(service, 'get_health', lambda port: port != 8090)
    monkeypatch.setattr(service, 'recorded_process_alive', lambda p: False)
    monkeypatch.setattr(service, 'listener_present', lambda: False)
    launches = []
    class Child:
        def poll(self): return None
    monkeypatch.setattr(service, 'start_child', lambda c: launches.append(1) or Child())
    state = {}
    assert service.step({'output': tmp_path}, state) == 'starting'
    assert service.step({'output': tmp_path}, state) == 'existing_process_not_ready'
    assert launches == [1] and state['launch_count'] == 1


def test_actual_child_exit_allows_recovery(monkeypatch, tmp_path):
    monkeypatch.setattr(service, 'get_health', lambda port: port != 8090)
    monkeypatch.setattr(service, 'listener_present', lambda: False)
    class Ended:
        def poll(self): return 1
    replacement = object()
    monkeypatch.setattr(service, 'start_child', lambda c: replacement)
    state = {'child': Ended()}
    assert service.step({'output': tmp_path}, state) == 'starting'
    assert state['child'] is replacement
