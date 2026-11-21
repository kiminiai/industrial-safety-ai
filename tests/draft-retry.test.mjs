import test from 'node:test';
import assert from 'node:assert/strict';
import {renewFailedDraftKey} from '../src/utils/draft-retry.mjs';

test('confirmed failed runs permit a new key on the next explicit click', () => {
    for (const code of ['MODEL_OUTPUT_TRUNCATED','PREVIOUS_DRAFT_FAILED','MODEL_TIMEOUT','INVALID_MODEL_OUTPUT']) {
        assert.equal(renewFailedDraftKey({code}), true);
    }
});
test('unknown completion and running requests retain their original key', () => {
    for (const code of ['NETWORK_ERROR','REQUEST_TIMEOUT','REQUEST_CANCELLED','DRAFT_IN_PROGRESS','MODEL_BUSY','IDEMPOTENCY_CONFLICT']) {
        assert.equal(renewFailedDraftKey({code}), false);
    }
    assert.equal(renewFailedDraftKey(null), false);
});
