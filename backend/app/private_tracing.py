"""Opt-in, content-free LangSmith REST tracing. Never introspect application data.

No auto instrumentation, SDK callbacks, environment dump, traceback, request body,
model input/output, business ID, or arbitrary metadata reaches this transport.
"""
import asyncio
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import wraps
import inspect
import math
import os
import json
from pathlib import Path
import re
from queue import Queue, Full, Empty
from threading import Thread, Event, Lock
from time import perf_counter
from uuid import UUID, uuid4

import httpx

STAGES = frozenset({
    'assessment.generate', 'assessment.search', 'assessment.preview', 'assessment.save',
    'assessment.synthetic_flow', 'tbm.reference.synthetic_flow', 'tbm.reference.save',
    'retrieval.search', 'model.chat',
    'work.input', 'tbm.input', 'tbm.generate', 'tbm.adapt',
    'tbm.reference.input', 'tbm.reference.search', 'tbm.reference.preview',
    'tbm.reference.model',
})
ENDPOINTS = frozenset({'https://api.smith.langchain.com', 'https://eu.api.smith.langchain.com'})
PROJECT = 'safemate-private-dev'
_parent = ContextVar('private_trace_parent', default=None)
_recorder = None
_configuration = 'disabled'
_configuration_lock = Lock()


@dataclass(frozen=True)
class Settings:
    api_key: str = field(repr=False)
    endpoint: str = 'https://api.smith.langchain.com'
    workspace: str | None = None

    def __post_init__(self):
        if self.endpoint not in ENDPOINTS:
            raise ValueError('Use an approved LangSmith HTTPS endpoint.')
        if not isinstance(self.api_key, str) or not 16 <= len(self.api_key) <= 512 or not all(33 <= ord(c) <= 126 for c in self.api_key):
            raise ValueError('A private LangSmith API key is required.')
        if self.workspace is not None:
            UUID(self.workspace)


@dataclass(frozen=True)
class TraceEvent:
    """Only internally generated IDs, fixed codes, numeric timing, and UTC times."""
    phase: str
    span_id: str
    trace_id: str
    parent_id: str | None
    order: str
    stage: str
    timestamp: datetime
    duration_ms: float = 0
    outcome: str = 'ok'

    def wire(self):
        if self.stage not in STAGES or self.phase not in ('start', 'end') or self.outcome not in ('ok', 'error', 'cancelled'):
            raise ValueError('Unsupported trace event.')
        for value in (self.span_id, self.trace_id, self.parent_id):
            if value is not None:
                UUID(value)
        atom = r'\d{8}T\d{12}Z[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'
        if not re.fullmatch(atom + r'(?:\.' + atom + ')*', self.order):
            raise ValueError('Invalid internal span ordering.')
        if type(self.timestamp) is not datetime or self.timestamp.tzinfo != timezone.utc:
            raise ValueError('UTC timestamp required.')
        if not math.isfinite(self.duration_ms) or self.duration_ms < 0:
            raise ValueError('Invalid timing.')
        if self.phase == 'start':
            # No arbitrary metadata parameter exists on this boundary.
            data = {'id': self.span_id, 'trace_id': self.trace_id, 'name': self.stage,
                    'run_type': 'llm' if self.stage.endswith('model') or self.stage == 'model.chat' else 'chain',
                    'session_name': PROJECT, 'start_time': self.timestamp.isoformat(),
                    'dotted_order': self.order, 'inputs': {}}
            if self.parent_id:
                data['parent_run_id'] = self.parent_id
            return 'POST', '/runs', data
        data = {'trace_id': self.trace_id, 'dotted_order': self.order,
                'end_time': self.timestamp.isoformat(), 'outputs': {},
                'extra': {'metadata': {'duration_ms': round(self.duration_ms, 3), 'outcome': self.outcome}}}
        if self.parent_id:
            data['parent_run_id'] = self.parent_id
        if self.outcome != 'ok':
            data['error'] = 'operation_cancelled' if self.outcome == 'cancelled' else 'operation_failed'
        return 'PATCH', '/runs/' + self.span_id, data


class LangSmithTransport:
    def __init__(self, settings, *, transport=None):
        self.settings = settings
        self.receipt_file = os.environ.get('SAFEMATE_LANGSMITH_RECEIPT_FILE') or None
        headers = {'x-api-key': settings.api_key}
        if settings.workspace:
            headers['x-tenant-id'] = settings.workspace
        self.client = httpx.Client(headers=headers, timeout=1.0, trust_env=False,
                                   follow_redirects=False, transport=transport)

    def send(self, event):
        method, path, data = event.wire()
        # Recheck at the final egress boundary, even if a caller replaces settings.
        if self.settings.endpoint not in ENDPOINTS:
            raise ValueError('Unapproved destination.')
        # stream avoids retaining arbitrary remote response/error bodies.
        with self.client.stream(method, self.settings.endpoint + path, json=data) as response:
            if not 200 <= response.status_code < 300:
                raise RuntimeError('Trace delivery failed.')
        # Local delivery receipts contain the same closed-schema timing data,
        # never request bodies, headers, credentials, or remote response text.
        if self.receipt_file:
            try:
                with Path(self.receipt_file).open('a', encoding='utf-8') as receipt:
                    receipt.write(json.dumps({'phase': event.phase, 'span_id': event.span_id,
                        'trace_id': event.trace_id, 'parent_id': event.parent_id, 'stage': event.stage,
                        'timestamp': event.timestamp.isoformat(), 'duration_ms': round(event.duration_ms, 3),
                        'outcome': event.outcome, 'accepted': True}) + '\n')
            except OSError:
                pass  # A local receipt failure cannot break successful tracing.

    def close(self):
        self.client.close()


class Recorder:
    def __init__(self, transport, *, capacity=128):
        self.transport = transport
        self.queue = Queue(maxsize=capacity)
        self.stop = Event()
        self.closing = Event()
        self.admission_lock = Lock()
        self.dropped = self.failed = self.sent = 0
        self.worker = Thread(target=self._work, name='private-trace-export', daemon=True)
        self.worker.start()

    def submit(self, event):
        with self.admission_lock:
            try:
                if self.closing.is_set() or self.stop.is_set():
                    return
                self.queue.put_nowait(event)
            except Full:
                self.dropped += 1

    def _work(self):
        try:
            while not self.stop.is_set():
                try:
                    event = self.queue.get(timeout=.05)
                except Empty:
                    continue
                try:
                    if self.stop.is_set():
                        self.dropped += 1
                        continue
                    self.transport.send(event)
                    self.sent += 1
                except Exception:
                    # Never log str(exc), repr(exc), upstream body, URL or stack.
                    self.failed += 1
                finally:
                    self.queue.task_done()
        finally:
            self.transport.close()

    def flush(self, timeout=2):
        deadline = perf_counter() + timeout
        while self.queue.unfinished_tasks and perf_counter() < deadline:
            self.stop.wait(.005)
        return not self.queue.unfinished_tasks

    def close(self):
        # Stop accepting work, but let already-completed spans reach LangSmith.
        # The bounded drain must never make API shutdown wait on a slow service
        # indefinitely. The production HTTP transport has its own 1s timeout.
        with self.admission_lock:
            self.closing.set()
        self.flush(timeout=1)
        self.stop.set()
        while True:
            try:
                self.queue.get_nowait()
                self.queue.task_done()
                self.dropped += 1
            except Empty:
                break
        self.worker.join(timeout=1)


def configure_from_env():
    """Explicit application startup only. Standard auto-tracing flags are ignored."""
    global _recorder, _configuration
    with _configuration_lock:
        if _recorder is not None:
            return
        if os.environ.get('SAFEMATE_LANGSMITH_ENABLED', '0') != '1':
            _configuration = 'disabled'
            return
        try:
            key = os.environ.get('LANGSMITH_API_KEY', '')
            if not key and os.environ.get('SAFEMATE_LANGSMITH_KEY_FILE'):
                file = Path(os.environ['SAFEMATE_LANGSMITH_KEY_FILE'])
                if not file.is_absolute() or file.stat().st_size > 1024:
                    raise ValueError('Use a bounded absolute private key file.')
                key = file.read_text(encoding='utf-8-sig').strip()
            settings = Settings(api_key=key,
                                endpoint=os.environ.get('LANGSMITH_ENDPOINT', 'https://api.smith.langchain.com'),
                                workspace=os.environ.get('LANGSMITH_WORKSPACE_ID') or None)
            _recorder = Recorder(LangSmithTransport(settings))
            _configuration = 'configured'
        except Exception:
            # A missing/invalid tracing config must not take down the business API.
            _configuration = 'not_configured'


def shutdown():
    global _recorder, _configuration
    recorder, _recorder = _recorder, None
    _configuration = 'disabled'
    if recorder is not None:
        recorder.close()


def status():
    recorder = _recorder
    return {'state': _configuration, 'enabled': recorder is not None,
            'content_exported': False, 'sent': recorder.sent if recorder else 0,
            'failed': recorder.failed if recorder else 0, 'dropped': recorder.dropped if recorder else 0}


def trace_stage(stage):
    if stage not in STAGES:
        raise ValueError('Stage must be a fixed allowlisted name.')

    def decorate(fn):
        def begin():
            recorder = _recorder
            if recorder is None:
                return None
            timestamp = datetime.now(timezone.utc)
            span_id = str(uuid4())
            parent = _parent.get()
            trace_id = parent[1] if parent else span_id
            order = (parent[2] + '.' if parent else '') + timestamp.strftime('%Y%m%dT%H%M%S%fZ') + span_id
            event = TraceEvent('start', span_id, trace_id, parent[0] if parent else None, order, stage, timestamp)
            recorder.submit(event)
            token = _parent.set((span_id, trace_id, order))
            return recorder, event, token, perf_counter()

        def end(context, outcome):
            if context is None:
                return
            recorder, event, token, started = context
            _parent.reset(token)
            recorder.submit(TraceEvent('end', event.span_id, event.trace_id, event.parent_id,
                                       event.order, stage, datetime.now(timezone.utc),
                                       max(0, (perf_counter()-started)*1000), outcome))

        if inspect.iscoroutinefunction(fn):
            @wraps(fn)
            async def asynchronous(*args, **kwargs):
                context, outcome = begin(), 'ok'
                try:
                    return await fn(*args, **kwargs)
                except BaseException as exc:
                    outcome = 'cancelled' if isinstance(exc, asyncio.CancelledError) else 'error'
                    raise
                finally:
                    end(context, outcome)
            return asynchronous
        @wraps(fn)
        def synchronous(*args, **kwargs):
            context, outcome = begin(), 'ok'
            try:
                return fn(*args, **kwargs)
            except BaseException:
                outcome = 'error'
                raise
            finally:
                end(context, outcome)
        return synchronous
    return decorate
