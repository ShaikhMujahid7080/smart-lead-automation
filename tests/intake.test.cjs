const { test } = require('node:test');
const assert = require('node:assert/strict');
const { normalizeSubmission } = require('../core/intake.js');

const schema = {
  site: 'demo', formId: '770',
  fields: {
    name: { source: 'full-name', type: 'string', required: true },
    email: { source: 'email', type: 'email', required: true },
    count: { source: 'count', type: 'number', required: false },
    active: { source: 'active', type: 'boolean', required: false },
    course: { source: 'course', type: 'string', required: false, choices: ['Python', 'Java'] },
  },
};
const valid = { 'full-name': '  Jane Doe ', email: ' JANE@EXAMPLE.COM ' };
const run = (body, headers = {}, extra = {}) =>
  normalizeSubmission({ body, headers, ...extra }, schema, '42');

test('normalizes configured fields and preserves supplied reference', () => {
  const result = run({ ...valid, count: '12.5', active: 'false', course: ' Python ', ignored: 'secret' },
    { 'x-submission-id': 'abc-123' });
  assert.equal(result.statusCode, 200);
  assert.equal(result.lead.submission_id, 'abc-123');
  assert.deepEqual({ ...result.lead.fields }, {
    name: 'Jane Doe', email: 'jane@example.com', count: 12.5, active: false, course: 'Python',
  });
  assert.equal(result.lead.form_id, '770');
  assert.equal(run(valid).lead.submission_id, 'run-42');
});

test('rejects malformed bodies, files, IDs and mismatched forms', () => {
  for (const body of [null, [], 'bad', 42]) assert.equal(run(body).statusCode, 400);
  assert.equal(run(valid, {}, { hasBinary: true }).response.code, 'files_not_supported');
  assert.equal(run(valid, { 'x-submission-id': '../bad id' }).statusCode, 400);
  assert.equal(run({ ...valid, _wpcf7: '771' }).response.code, 'form_id_mismatch');
});

test('reports missing fields and invalid values without echoing input', () => {
  const result = run({ 'full-name': ' ', email: 'bad', count: 'Infinity', active: 'yes', course: 'C++' });
  assert.equal(result.statusCode, 422);
  assert.deepEqual(result.response.details.map(d => d.code),
    ['required', 'invalid_type', 'invalid_type', 'invalid_type', 'invalid_choice']);
  assert.equal(result.lead, undefined);
  assert.equal(JSON.stringify(result.response).includes('C++'), false);
  assert.equal(run({ ...valid, 'full-name': ['Jane'] }).statusCode, 422);
});
