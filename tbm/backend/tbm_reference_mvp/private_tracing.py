"""Use the reviewed backend exporter; older backends stay functional and untraced."""
try:
    from app.private_tracing import trace_stage, configure_from_env, shutdown
    AVAILABLE = True
except ModuleNotFoundError as exc:
    if exc.name != 'app.private_tracing':
        raise
    AVAILABLE = False

    def trace_stage(stage):
        return lambda fn: fn

    def configure_from_env():
        pass

    def shutdown():
        pass
